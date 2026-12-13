#include "h_files.h"
#include "rdm.h"
#include "gpio.h"
#include "update_service.h"
#include "../Boot/target_config.h"
#include "../Boot/boot_request_stm32h743.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define APP_VERSION_ID ((FW_VERSION_MAJOR << 16) | (FW_VERSION_MINOR << 8) | FW_VERSION_PATCH)

bool UpdateService_PhysicalAccess(void)
{
    return HAL_GPIO_ReadPin(ENC_P_GPIO_Port, ENC_P_Pin) == GPIO_PIN_RESET;
}

bool UpdateService_Ready(void)
{
    return !RDM_SavePending() && !ee_nfc_bus_reserved && !Relay_PulseActive();
}

void UpdateService_TryReset(void)
{
    uint32_t lock = __get_PRIMASK();
    __disable_irq();
    if (UpdateService_PhysicalAccess() && UpdateService_Ready() &&
        !DMX512_TxBusy() && BootRequestTarget_Set(BOOT_REQUEST_MAGIC))
    {
        /* Nessuna nuova azione del timer USART/relè dopo il controllo. */
        NVIC_SystemReset();
    }
    __set_PRIMASK(lock);
}

/* Main: ingresso automatico dopo la sequenza DMX validata dal ricevitore. */
void UpdateService_TryDmxReset(void)
{
    uint32_t lock = __get_PRIMASK();
    __disable_irq();
    if (UpdateService_Ready() && DMX512_UpdateRxReady() && BootRequestTarget_Set(BOOT_DMX_REQUEST_MAGIC))
    {
        NVIC_SystemReset();
    }
    __set_PRIMASK(lock);
}

static bool ValidVersion(const char *arg)
{
    if (!arg || strncmp(arg, "version=", 8u) != 0 || strlen(arg + 8u) != 8u)
    {
        return false;
    }
    const char *version = arg + 8u;
    return version[0] == '0' && version[1] == '0' &&
           strspn(version, "0123456789ABCDEFabcdef") == 8u &&
           strtoul(version, NULL, 16) != 0u;
}

bool UpdateService_Cdc(char *line, char *response, size_t capacity, bool *enter)
{
    if (*line++ != '@')
    {
        return false;
    }
    char *command = NULL;
    unsigned long id = 0u;
    if (*line >= '1' && *line <= '9')
    {
        id = strtoul(line, &command, 10);
    }
    if (!command || *command != ' ' || id > UINT32_MAX || (size_t)(command - line) > 10u ||
        ((size_t)(command - line) == 10u && memcmp(line, "4294967295", 10u) > 0))
    {
        snprintf(response, capacity, "@0 ERR code=BAD_REQUEST\r\n");
        return true;
    }
    ++command;
    char *argument = strchr(command, ' ');
    if (argument)
    {
        *argument++ = '\0';
    }

    const char *result = "ERR code=UNKNOWN_COMMAND";
    char fields[224];
    if (strcmp(command, "device.capabilities") == 0 || strcmp(command, "help") == 0)
    {
        static const char *const reads[] =
        {
            "device.info", "device.identity", "device.capabilities", "system.status",
            "hw.status", "lighting.status", "ethernet.status", "rdm.status", "update.status", "update.dmx_status"
        };
        const unsigned read_count = sizeof reads / sizeof reads[0];
        unsigned long page = 0u;
        if (argument)
        {
            const char *value = argument + 5u;
            page = strncmp(argument, "page=", 5u) == 0 && *value &&
                   strspn(value, "0123456789") == strlen(value) ? strtoul(value, NULL, 10) : read_count + 1u;
        }
        if (page > read_count)
        {
            result = "ERR code=BAD_VALUE field=page";
        }
        else
        {
            bool writing = page == read_count;
            snprintf(fields, sizeof fields, "OK page=%lu total=%u command=%s argument=%s access=%s",
                     page, read_count + 1u, writing ? "update.enter" : reads[page],
                     writing ? "version" : "none", writing ? "physical_service" : "read");
            result = fields;
        }
    }
    else if (strcmp(command, "update.enter") == 0)
    {
        if (!ValidVersion(argument))
        {
            result = "ERR code=BAD_VALUE field=version";
        }
        else if (!UpdateService_PhysicalAccess())
        {
            result = "ERR code=INTERLOCK";
        }
        else if (!UpdateService_Ready())
        {
            result = "ERR code=BUSY";
        }
        else
        {
            *enter = true;
            result = "OK state=queued transport=SDU1";
        }
    }
    else if (argument && strcmp(argument, "page=0") != 0)
    {
        result = "ERR code=UNKNOWN_FIELD";
    }
    else if (strcmp(command, "device.info") == 0)
    {
        snprintf(fields, sizeof fields,
                 "OK protocol_major=1 protocol_minor=1 product_id=%08lX target_id=%08lX "
                 "app_version_id=%08lX manufacturer=%04X model=%04X request_max=256 response_max=256",
                 (unsigned long)ADSW_UPLOADER_PRODUCT_ID, (unsigned long)ADSW_UPDATE_TARGET_ID,
                 (unsigned long)APP_VERSION_ID, BRAND_ESTA_MANUFACTURER_ID, ADSW_RDM_MODEL_ID);
        result = fields;
    }
    else if (strcmp(command, "device.identity") == 0)
    {
        rdm_diagnostics_t rdm;
        RDM_GetDiagnostics(&rdm);
        snprintf(fields, sizeof fields, "OK uid_valid=%u uid=%02X%02X%02X%02X%02X%02X",
                 (unsigned)rdm.enabled, rdm.uid[0], rdm.uid[1], rdm.uid[2], rdm.uid[3], rdm.uid[4], rdm.uid[5]);
        result = fields;
    }
    else if (strcmp(command, "system.status") == 0)
    {
        snprintf(fields, sizeof fields, "OK uptime_ms=%lu relay_enable=%u",
                 (unsigned long)HAL_GetTick(), (unsigned)Relay_EnableCommandActive());
        result = fields;
    }
    else if (strcmp(command, "hw.status") == 0)
    {
        snprintf(fields, sizeof fields, "OK mcu=STM32H743 flash_kib=%u dev_id=%03lX rev_id=%04lX",
                 (unsigned)*(const volatile uint16_t *)FLASHSIZE_BASE,
                 (unsigned long)(DBGMCU->IDCODE & 0xFFFu), (unsigned long)(DBGMCU->IDCODE >> 16));
        result = fields;
    }
    else if (strcmp(command, "lighting.status") == 0)
    {
        snprintf(fields, sizeof fields, "OK relay_mask=%03X inputs=%X manual=%u port_role=%u",
                 Relay_GetOnMask(), GPIO_DigitalInputsActiveMask(),
                 (unsigned)Relay_ManualActive(), (unsigned)dmx_port_mode);
        result = fields;
    }
    else if (strcmp(command, "ethernet.status") == 0)
    {
        LAN9303_PortDiagnostics ports[2];
        LAN9303_ReadPortDiagnostics(ports);
        snprintf(fields, sizeof fields, "OK state=%u port1_valid=%u port1_link=%u port2_valid=%u port2_link=%u",
                 (unsigned)NET_GetDiagState(), (unsigned)ports[0].link_valid, (unsigned)ports[0].link_up,
                 (unsigned)ports[1].link_valid, (unsigned)ports[1].link_up);
        result = fields;
    }
    else if (strcmp(command, "rdm.status") == 0)
    {
        rdm_diagnostics_t rdm;
        RDM_GetDiagnostics(&rdm);
        snprintf(fields, sizeof fields, "OK enabled=%u valid=%lu late=%lu malformed=%lu busy=%lu",
                 (unsigned)rdm.enabled, (unsigned long)rdm.valid, (unsigned long)rdm.late,
                 (unsigned long)rdm.malformed, (unsigned long)rdm.busy);
        result = fields;
    }
    else if (strcmp(command, "update.status") == 0)
    {
        snprintf(fields, sizeof fields, "OK ready=%u interlock=%u marker=1 transport=SDU1 boot_version=%08lX",
                 (unsigned)UpdateService_Ready(), (unsigned)UpdateService_PhysicalAccess(),
                 (unsigned long)ADSW_BOOT_VERSION);
        result = fields;
    }
    else if (strcmp(command, "update.dmx_status") == 0)
    {
        char rx[120];
        DMX512_FormatUpdateDiagnostics(rx, sizeof rx);
        snprintf(fields, sizeof fields, "OK %s boot=%08lX", rx, (unsigned long)BootDmxDiagnostic_Read());
        result = fields;
    }
    snprintf(response, capacity, "@%lu %s\r\n", id, result);
    return true;
}
