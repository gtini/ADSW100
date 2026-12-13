#include "main.h"
#include "target_config.h"
#include "platform_boot.h"
#include "boot_request_stm32h743.h"
#include "boot_usb_cdc.h"
#include "boot_usb_protocol.h"
#include "boot_dmx.h"

#include "../Inc/update_identity.h"

static Update_Context update;
static FirmwareTransfer_Context transfer;
static BootProtocol_Context usb;
static BootDMX_Context dmx;
volatile uint32_t boot_validation_status;
#define BOOT_DMX_START_TIMEOUT_MS 16000u

static bool PhysicalRecovery(void)
{
    /* Encoder premuto durante il reset, anche se l'app valida si blocca in avvio. */
    ENC_P_GPIO_Port->PUPDR = (ENC_P_GPIO_Port->PUPDR & ~3u) | 1u;
    ENC_P_GPIO_Port->MODER &= ~3u;
    uint32_t start = BootUSB_Milliseconds();
    do
    {
        if ((ENC_P_GPIO_Port->IDR & ENC_P_Pin) != 0u)
        {
            return false;
        }
        IWDG1->KR = 0xAAAAu;
    }
    while (BootUSB_Milliseconds() - start < 25u);
    return true;
}

void Boot_Main(void)
{
    const ImageValidation_Config config =
    {
        ADSW_UPLOADER_PRODUCT_ID, ADSW_UPDATE_TARGET_ID, APP_START, APP_LIMIT,
        APP_VECTOR_OFFSET, APP_COMMIT_OFFSET, APP_COMMIT_SLOT_SIZE
    };
    BootPlatform_Init();
    uint32_t request = BootRequestTarget_Consume();
    bool manual = request == 0u && PhysicalRecovery();
    bool requested = request != 0u || manual;
    ImageValidation_Result image;
    bool valid = BootPlatform_FlashCompatible() && ImageValidation_ValidateApplication(&config, &image);
    bool dmx_requested = request == BOOT_DMX_REQUEST_MAGIC;
    boot_validation_status = valid ? 2u : 3u;
    if (valid && !requested)
    {
        BootPlatform_Jump(&image);
    }
    BootUSB_DeviceInfo info =
    {
        {
            ADSW_UPLOADER_PRODUCT_ID, ADSW_UPDATE_TARGET_ID, APP_START, APP_LIMIT, APP_VECTOR_OFFSET,
            APP_COMMIT_OFFSET, APP_COMMIT_SLOT_SIZE, TARGET_FLASH_PROGRAM_UNIT,
            TARGET_FLASH_ERASE_UNIT, BOOT_USB_BLOCK_SIZE, ADSW_BOOT_VERSION, 1u,
            0u, 0u, 0u, 0u
        }
    };
    const uint32_t *uid = (const uint32_t *)(uintptr_t)UID_BASE;
    for (unsigned i = 0u; i < 3u; ++i)
    {
        info.fields[12u + i] = uid[i];
    }
    info.fields[15u] = requested ? 2u : 1u;
    Update_Init(&update, &config);
    FirmwareTransfer_Init(&transfer, &update);
    BootProtocol_Init(&usb, &update, &info);
    BootProtocol_BindTransfer(&usb, &transfer);
    bool usb_ready = !dmx_requested && BootUSB_Init();
    BootDMX_Init(&dmx, dmx_requested);
    uint32_t entry_at = BootUSB_Milliseconds();
    for (;;)
    {
        IWDG1->KR = 0xAAAAu;
        uint32_t now = BootUSB_Milliseconds();
        if (BootDMX_Poll(&dmx, &transfer, now))
        {
            NVIC_SystemReset();
        }
        if (dmx_requested && valid && transfer.owner == FIRMWARE_OWNER_NONE &&
            now - entry_at >= BOOT_DMX_START_TIMEOUT_MS)
        {
            /* Il motore potrebbe aver già cancellato il commit. Torna all'app solo
               dopo una nuova verifica completa, altrimenti resta in recovery. */
            valid = ImageValidation_ValidateApplication(&config, &image);
            if (valid)
            {
                BootDmxDiagnostic_Record((uint32_t)BOOT_DMX_NO_TRANSFER << 28);
                NVIC_SystemReset();
            }
        }
        if (!dmx_requested && BootUSB_Suspended() && transfer.owner != FIRMWARE_OWNER_DMX)
        {
            BootProtocol_ResetSession(&usb);
            usb_ready = BootUSB_Init();
        }
        if (usb_ready && !BootUSB_Suspended())
        {
            BootUSB_Poll();
            if (BootUSB_TakeResetEvent())
            {
                BootProtocol_ResetSession(&usb);
            }
            BootProtocol_Poll(&usb);
            if (BootProtocol_ShouldReboot(&usb))
            {
                BootUSB_Reboot();
            }
        }
    }
}
