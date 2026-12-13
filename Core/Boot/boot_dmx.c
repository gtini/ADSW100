#include "boot_dmx.h"
#include "target_config.h"
#include "boot_request_stm32h743.h"
#include "boot_usb_cdc.h"
#include "stm32h743xx.h"
#include "../Inc/update_identity.h"
#include "../Update/image_format.h"

#define BOOT_DMX_FRAME_TIMEOUT_MS 250u

static void Record(const BootDMX_Context *context, unsigned phase)
{
    BootDmxDiagnostic_Record((uint32_t)phase << 28 | (uint32_t)context->blocks << 16 |
                             (uint32_t)context->initiates << 8 | context->sessions);
}

void BootDMX_Init(BootDMX_Context *context, bool requested)
{
    context->index = -2;
    if (requested)
    {
        Record(context, BOOT_DMX_ENTERED);
    }
    /* PD8 è già forzato RX dalla piattaforma. PB15 USART1_RX AF4, HSI 64 MHz. */
    RCC->AHB4ENR |= RCC_AHB4ENR_GPIOBEN;
    (void)RCC->AHB4ENR;
    GPIOB->MODER = (GPIOB->MODER & ~(3u << 30)) | (2u << 30);
    GPIOB->PUPDR &= ~(3u << 30);
    GPIOB->AFR[1] = (GPIOB->AFR[1] & ~(15u << 28)) | (4u << 28);
    RCC->D2CCIP2R = (RCC->D2CCIP2R & ~RCC_D2CCIP2R_USART16SEL) |
                   (3u << RCC_D2CCIP2R_USART16SEL_Pos);
    RCC->APB2ENR |= RCC_APB2ENR_USART1EN;
    (void)RCC->APB2ENR;
    RCC->APB2RSTR |= RCC_APB2RSTR_USART1RST;
    RCC->APB2RSTR &= ~RCC_APB2RSTR_USART1RST;
    USART1->CR1 = 0u;
    USART1->CR2 = USART_CR2_STOP_1;
    USART1->CR3 = 0u;
    USART1->BRR = 256u;
    USART1->CR1 = USART_CR1_RE | USART_CR1_UE;
}

static bool Dispatch(BootDMX_Context *context, FirmwareTransfer_Context *transfer, uint32_t now)
{
    DmxFW_Message message;
    if (!DmxFW_Parse(context->slots, context->count, &message) || message.session_id == 0u ||
        message.product_id != ADSW_UPLOADER_PRODUCT_ID || message.target_id != ADSW_UPDATE_TARGET_ID)
    {
        return false;
    }
    switch (message.command)
    {
    case DMX_FW_INITIATE:
    {
        if (!ImageValidation_ValidateDescriptor(&transfer->update->config, message.descriptor) ||
            message.image_size != APP_VECTOR_OFFSET + Image_ReadU32(message.descriptor + 24))
        {
            break;
        }
        bool new_session = transfer->owner == FIRMWARE_OWNER_NONE;
        if (new_session)
        {
            /* Durante l'erase e il trasferimento il polling è riservato alla USART. */
            BootUSB_Suspend();
        }
        if (FirmwareTransfer_Initiate(transfer, FIRMWARE_OWNER_DMX, message.session_id, message.image_size,
                                      message.file_crc, message.descriptor, now))
        {
            if (context->initiates != UINT8_MAX) ++context->initiates;
            if (new_session)
            {
                context->blocks = 0u;
                if (context->sessions != UINT8_MAX) ++context->sessions;
            }
            Record(context, BOOT_DMX_RECEIVING);
        }
        break;
    }
    case DMX_FW_TRANSFER:
    {
        uint32_t next = Update_GetStatus(transfer->update).next_offset;
        FirmwareTransfer_Write(transfer, FIRMWARE_OWNER_DMX, message.session_id, message.offset, message.data,
                               message.data_length, message.packet_crc, now);
        if (message.offset == next && Update_GetStatus(transfer->update).next_offset == next + message.data_length)
        {
            if (context->blocks != 0xFFFu) ++context->blocks;
            Record(context, BOOT_DMX_RECEIVING);
        }
        break;
    }
    case DMX_FW_FINALIZE:
    {
        if (transfer->owner != FIRMWARE_OWNER_DMX || transfer->state != FIRMWARE_TRANSFER_RECEIVING ||
            message.session_id != transfer->session_id || message.image_size != transfer->image_size ||
            message.file_crc != transfer->file_crc || transfer->running_crc != transfer->file_crc ||
            Update_GetStatus(transfer->update).next_offset != message.image_size)
        {
            break;
        }
        if (FirmwareTransfer_Finalize(transfer, FIRMWARE_OWNER_DMX, message.session_id, message.image_size,
                                      message.file_crc, now))
        {
            Record(context, BOOT_DMX_COMPLETE);
            return true;
        }
        Record(context, BOOT_DMX_RETRY);
        break;
    }
    case DMX_FW_CANCEL:
        /* Il broadcast CANCEL ha valore di trasporto. Il timeout libera la sessione
           anche se la linea interrompe il trasferimento. */
        if (transfer->owner == FIRMWARE_OWNER_DMX && message.session_id == transfer->session_id)
        {
            FirmwareTransfer_Cancel(transfer, FIRMWARE_OWNER_DMX, message.session_id);
            Record(context, BOOT_DMX_RETRY);
        }
        break;
    default:
        break;
    }
    return false;
}

bool BootDMX_Poll(BootDMX_Context *context, FirmwareTransfer_Context *transfer, uint32_t now)
{
    bool was_receiving = transfer->owner == FIRMWARE_OWNER_DMX;
    FirmwareTransfer_Poll(transfer, FIRMWARE_OWNER_DMX, now, BOOT_DMX_SESSION_TIMEOUT_MS);
    if (was_receiving && transfer->owner == FIRMWARE_OWNER_NONE)
    {
        Record(context, BOOT_DMX_RETRY);
    }
    if (context->index >= -1 && now - context->last_byte >= BOOT_DMX_FRAME_TIMEOUT_MS)
    {
        context->index = -2;
    }
    uint32_t flags = USART1->ISR;
    uint32_t errors = flags & (USART_ISR_FE | USART_ISR_NE | USART_ISR_ORE | USART_ISR_PE);
    if ((flags & USART_ISR_RXNE_RXFNE) == 0u && errors == 0u)
    {
        return false;
    }
    uint8_t byte = (uint8_t)USART1->RDR;
    context->last_byte = now;
    if (errors != 0u)
    {
        USART1->ICR = USART_ICR_FECF | USART_ICR_NECF | USART_ICR_ORECF | USART_ICR_PECF;
        context->count = context->expected = 0u;
        context->index = errors == USART_ISR_FE && byte == 0u ? -1 : -2;
    }
    else if (context->index == -1)
    {
        context->index = byte == DMX_FW_START_CODE ? 0 : -2;
    }
    else if (context->index >= 0)
    {
        context->slots[context->count++] = byte;
        if (context->count == 5u)
        {
            context->expected = DmxFW_MessageLength(context->slots, context->count);
            if (context->expected == 0u)
            {
                context->index = -2;
            }
        }
        if (context->count == context->expected)
        {
            context->index = -2;
            return Dispatch(context, transfer, now);
        }
    }
    return false;
}
