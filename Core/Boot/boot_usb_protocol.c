#include "boot_usb_protocol.h"
#include "boot_usb_cdc.h"
#include <string.h>
#include "../Update/image_format.h"
#include "../Update/crc32.h"

/* Codifica value in quattro byte little-endian nel buffer chiamante. */
static void PutU32(uint8_t *data, uint32_t value)
{
    for (unsigned i = 0u; i < 4u; i++)
    {
        data[i] = (uint8_t)(value >> (i * 8u));
    }
}


/* Prepara risposta SDU1 con lunghezza in byte, request ID e CRC32; solo main boot. */
static void Reply(BootProtocol_Context *context, uint8_t command, uint32_t payload_size)
{
    PutU32(context->reply, BOOT_USB_MAGIC);
    context->reply[4] = BOOT_USB_PROTOCOL_VERSION;
    context->reply[5] = command;
    context->reply[6] = (uint8_t)payload_size;
    context->reply[7] = (uint8_t)(payload_size >> 8);
    PutU32(context->reply + 8, context->request_id);
    uint32_t end = BOOT_USB_HEADER_SIZE + payload_size;
    PutU32(context->reply + end, ImageCRC32_Calculate(context->reply, end));
    context->reply_size = end + 4u;
}


/* Serializza stato/errori/offset del motore nella risposta binaria. */
static void Status(BootProtocol_Context *context, uint8_t response)
{
    Update_Status status = Update_GetStatus(context->update);
    uint8_t *out = context->reply + BOOT_USB_HEADER_SIZE;
    PutU32(out, status.state);
    PutU32(out + 4, context->last_error);
    PutU32(out + 8, status.error);
    PutU32(out + 12, status.received_bytes);
    PutU32(out + 16, status.next_offset);
    PutU32(out + 20, status.platform_error);
    PutU32(out + 24, status.hardware_flags);
    Reply(context, response, 28u);
}


/* Prepara NACK con codice diagnostico; non modifica la Flash. */
static void Reject(BootProtocol_Context *context, BootUSB_Error error)
{
    context->last_error = error;
    Status(context, BOOT_USB_NACK);
}


/* Converte gli errori del motore nei codici SDU1 Studio Due invariati. */
static BootUSB_Error EngineError(Update_Error error)
{
    switch (error)
    {
    case UPDATE_OK:
        return BOOT_USB_OK;
    case UPDATE_ERR_SEQUENCE:
        return BOOT_USB_ERR_OFFSET;
    case UPDATE_ERR_ERASE:
        return BOOT_USB_ERR_ERASE;
    case UPDATE_ERR_PROGRAM:
        return BOOT_USB_ERR_PROGRAM;
    case UPDATE_ERR_CRC:
        return BOOT_USB_ERR_PAYLOAD_CRC;
    case UPDATE_ERR_COMMIT:
        return BOOT_USB_ERR_COMMIT;
    case UPDATE_ERR_FLASH:
        return BOOT_USB_ERR_FLASH;
    default:
        return BOOT_USB_ERR_METADATA;
    }
}


/* Valida frame, identita e ownership prima di invocare il motore condiviso. */
static void Dispatch(BootProtocol_Context *context)
{
    uint8_t command = context->frame[5];
    uint32_t size = Image_ReadU16(context->frame + 6);
    const uint8_t *data = context->frame + BOOT_USB_HEADER_SIZE;
    context->request_id = Image_ReadU32(context->frame + 8);
    if (ImageCRC32_Calculate(context->frame, context->expected - 4u) !=
        Image_ReadU32(context->frame + context->expected - 4u))
    {
        Reject(context, BOOT_USB_ERR_FRAME_CRC);
        return;
    }
    if (context->frame[4] != BOOT_USB_PROTOCOL_VERSION)
    {
        Reject(context, BOOT_USB_ERR_VERSION);
        return;
    }
    if ((command == BOOT_USB_BEGIN && size != IMAGE_DESCRIPTOR_SIZE) ||
        (command == BOOT_USB_WRITE && (size < 5u || size > BOOT_USB_MAX_PAYLOAD)) ||
        (command != BOOT_USB_BEGIN && command != BOOT_USB_WRITE && size != 0u))
    {
        Reject(context, BOOT_USB_ERR_LENGTH);
        return;
    }
    Update_State state = Update_GetStatus(context->update).state;
    Update_Error result = UPDATE_OK;
    /* HELLO/STATUS restano leggibili; nessun comando USB puo' preemptare DMX. */
    if (context->transfer != NULL && context->transfer->owner == FIRMWARE_OWNER_DMX && command != BOOT_USB_HELLO &&
        command != BOOT_USB_STATUS)
    {
        Reject(context, BOOT_USB_ERR_STATE);
        return;
    }
    switch (command)
    {
    case BOOT_USB_HELLO:
        for (unsigned i = 0u; i < 16u; i++)
        {
            PutU32(context->reply + BOOT_USB_HEADER_SIZE + i * 4u, context->info.fields[i]);
        }
        Reply(context, BOOT_USB_INFO, 64u);
        break;
    case BOOT_USB_STATUS:
        Status(context, BOOT_USB_STATUS_REPLY);
        break;
    case BOOT_USB_BEGIN:
        if (Image_ReadU32(data + 8) != context->update->config.product_id)
        {
            Reject(context, BOOT_USB_ERR_PRODUCT);
            return;
        }
        if (Image_ReadU32(data + 12) != context->update->config.target_id)
        {
            Reject(context, BOOT_USB_ERR_TARGET);
            return;
        }
        /* BEGIN ritrasmesso dopo ACK perso: stesso descriptor, nessun secondo erase. */
        if (state == UPDATE_RECEIVING && context->transfer != NULL &&
            context->transfer->owner == FIRMWARE_OWNER_USB &&
            memcmp(context->update->descriptor, data, IMAGE_DESCRIPTOR_SIZE) == 0)
        {
            break;
        }
        if (state != UPDATE_IDLE && state != UPDATE_ERROR && state != UPDATE_COMPLETE)
        {
            Reject(context, BOOT_USB_ERR_STATE);
            return;
        }
        if (!ImageValidation_ValidateDescriptor(&context->update->config, data))
        {
            Reject(context, BOOT_USB_ERR_METADATA);
            return;
        }
        if (context->transfer != NULL && !FirmwareTransfer_Claim(context->transfer, FIRMWARE_OWNER_USB))
        {
            Reject(context, BOOT_USB_ERR_STATE);
            return;
        }

        result = Update_Begin(context->update, data);

        break;
    case BOOT_USB_WRITE:
        if (state != UPDATE_RECEIVING || (context->transfer != NULL && context->transfer->owner != FIRMWARE_OWNER_USB))
        {
            Reject(context, BOOT_USB_ERR_STATE);
            return;
        }

        result = Update_WriteBlock(context->update, Image_ReadU32(data), data + 4, size - 4u);

        break;
    case BOOT_USB_END:
        if (state == UPDATE_COMPLETE && context->transfer != NULL &&
            context->transfer->owner == FIRMWARE_OWNER_USB)
        {
            break;
        }
        if (state != UPDATE_RECEIVING || (context->transfer != NULL && context->transfer->owner != FIRMWARE_OWNER_USB))
        {
            Reject(context, BOOT_USB_ERR_STATE);
            return;
        }

        result = Update_Finalize(context->update);

        /* USB conserva l'ownership fino a REBOOT/disconnect: END e REBOOT sono separati. */
        break;
    case BOOT_USB_ABORT:
        result = Update_Abort(context->update);
        if (context->transfer != NULL)
        {
            FirmwareTransfer_Release(context->transfer, FIRMWARE_OWNER_USB);
        }
        break;
    case BOOT_USB_REBOOT:
        if (state == UPDATE_RECEIVING || state == UPDATE_ERASING || state == UPDATE_VERIFYING)
        {
            Reject(context, BOOT_USB_ERR_STATE);
            return;
        }
        if (context->transfer != NULL && !FirmwareTransfer_Claim(context->transfer, FIRMWARE_OWNER_USB))
        {
            Reject(context, BOOT_USB_ERR_STATE);
            return;
        }
        context->reboot = true;
        break;
    default:
        Reject(context, BOOT_USB_ERR_COMMAND);
        return;
    }
    context->last_activity = BootUSB_Milliseconds();
    if (command == BOOT_USB_HELLO || command == BOOT_USB_STATUS)
    {
        return;
    }
    context->last_error = EngineError(result);
    if (command == BOOT_USB_ABORT && result == UPDATE_OK)
    {
        context->last_error = BOOT_USB_ERR_ABORTED;
    }
    Status(context, result != UPDATE_OK ? BOOT_USB_NACK : command == BOOT_USB_END ? BOOT_USB_UPDATE_OK : BOOT_USB_ACK);
}


/* Inizializza il parser SDU1 e copia DEVICE_INFO; nessun I/O Flash. */
void BootProtocol_Init(BootProtocol_Context *context, Update_Context *update, const BootUSB_DeviceInfo *info)
{
    uint8_t *bytes = (uint8_t *)context;
    for (size_t i = 0u; i < sizeof(*context); i++)
    {
        bytes[i] = 0u;
    }
    context->update = update;
    context->info = *info;
    context->last_activity = BootUSB_Milliseconds();
}


/* Collega il proprietario comune USB/DMX; contesti statici validi per tutta la sessione. */
void BootProtocol_BindTransfer(BootProtocol_Context *context, FirmwareTransfer_Context *transfer)
{
    context->transfer = transfer;
}


/* Scarta frame USB e annulla solo il trasferimento incompleto USB; conserva commit completo. */
void BootProtocol_ResetSession(BootProtocol_Context *context)
{
    bool owns = context->transfer == NULL || context->transfer->owner == FIRMWARE_OWNER_USB;
    Update_State state = Update_GetStatus(context->update).state;
    if (owns && (state == UPDATE_RECEIVING || (context->transfer != NULL && state == UPDATE_ERROR)))
    {

        context->last_error = Update_Abort(context->update) == UPDATE_OK ? BOOT_USB_ERR_ABORTED : BOOT_USB_ERR_FLASH;
    }
    if (owns && context->transfer != NULL)
    {
        FirmwareTransfer_Release(context->transfer, FIRMWARE_OWNER_USB);
    }
    context->count = context->expected = context->reply_size = 0u;
    context->reboot = false;
}


/* Serve un frame/risposta per giro; timeout in millisecondi, nessuna attesa di ricezione. */
void BootProtocol_Poll(BootProtocol_Context *context)
{
    uint32_t now = BootUSB_Milliseconds();
    if (context->count != 0u && now - context->last_byte >= BOOT_USB_FRAME_TIMEOUT_MS)
    {
        context->count = context->expected = 0u;
        context->last_error = BOOT_USB_ERR_TIMEOUT;
    }
    if ((context->transfer == NULL || context->transfer->owner == FIRMWARE_OWNER_USB) &&
        (Update_GetStatus(context->update).state == UPDATE_RECEIVING ||
         Update_GetStatus(context->update).state == UPDATE_ERROR ||
         Update_GetStatus(context->update).state == UPDATE_COMPLETE) &&
        now - context->last_activity >= BOOT_USB_SESSION_TIMEOUT_MS)
    {

        context->last_error = Update_Abort(context->update) == UPDATE_OK ? BOOT_USB_ERR_TIMEOUT : BOOT_USB_ERR_FLASH;
        context->count = context->expected = 0u;
        if (context->transfer != NULL)
        {
            FirmwareTransfer_Release(context->transfer, FIRMWARE_OWNER_USB);
        }
    }
    if (context->reply_size != 0u)
    {
        if (BootUSB_Send(context->reply, context->reply_size))
        {

            context->reply_size = 0u;
        }
        return;
    }
    uint8_t byte;
    while (BootUSB_ReadByte(&byte))
    {
        context->last_byte = now;
        context->frame[context->count++] = byte;
        if (context->count >= 4u && context->expected == 0u && Image_ReadU32(context->frame) != BOOT_USB_MAGIC)
        {
            /* Ricerca sync byte per byte, senza allocazioni o lunghezze non fidate. */
            for (uint32_t i = 1u; i < context->count; i++)
            {
                context->frame[i - 1u] = context->frame[i];
            }
            context->count--;
            continue;
        }
        if (context->count == BOOT_USB_HEADER_SIZE)
        {
            uint32_t length = Image_ReadU16(context->frame + 6);
            if (length > BOOT_USB_MAX_PAYLOAD)
            {
                context->request_id = Image_ReadU32(context->frame + 8);
                context->count = context->expected = 0u;
                Reject(context, BOOT_USB_ERR_LENGTH);
                return;
            }
            context->expected = BOOT_USB_HEADER_SIZE + length + 4u;
        }
        if (context->expected != 0u && context->count == context->expected)
        {
            Dispatch(context);
            context->count = context->expected = 0u;
            return;
        }
    }
}


/* True soltanto dopo richiesta REBOOT e trasmissione completa dell'ACK. */
bool BootProtocol_ShouldReboot(const BootProtocol_Context *context)
{
    return context->reboot && context->reply_size == 0u && BootUSB_TxIdle();
}
