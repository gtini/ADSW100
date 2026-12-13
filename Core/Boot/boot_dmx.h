#ifndef ADSW_BOOT_DMX_H
#define ADSW_BOOT_DMX_H

#include "firmware_transfer.h"
#include "../Update/dmx_fw_protocol.h"

#define BOOT_DMX_SESSION_TIMEOUT_MS 30000u

enum
{
    BOOT_DMX_ENTERED = 1u,
    BOOT_DMX_RECEIVING,
    BOOT_DMX_COMPLETE,
    BOOT_DMX_NO_TRANSFER = 5u,
    BOOT_DMX_RETRY
};

typedef struct
{
    uint8_t slots[DMX_FW_MAX_SLOTS];
    uint16_t count, expected;
    uint32_t last_byte;
    int16_t index;
    uint16_t blocks;
    uint8_t sessions, initiates;
} BootDMX_Context;

void BootDMX_Init(BootDMX_Context *context, bool requested);
/* Main boot, ricezione in polling; true dopo commit verificato in Flash. */
bool BootDMX_Poll(BootDMX_Context *context, FirmwareTransfer_Context *transfer, uint32_t now);

#endif
