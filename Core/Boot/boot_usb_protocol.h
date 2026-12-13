#ifndef BOOT_USB_PROTOCOL_H
#define BOOT_USB_PROTOCOL_H
#include "../Update/update_engine.h"
#include "firmware_transfer.h"
#define BOOT_USB_MAGIC UINT32_C(0x31554453)
#define BOOT_USB_PROTOCOL_VERSION 1u
#define BOOT_USB_HEADER_SIZE 12u
#define BOOT_USB_BLOCK_SIZE 1024u
#define BOOT_USB_MAX_PAYLOAD (4u + BOOT_USB_BLOCK_SIZE)
#define BOOT_USB_FRAME_SIZE (BOOT_USB_HEADER_SIZE + BOOT_USB_MAX_PAYLOAD + 4u)
#define BOOT_USB_SESSION_TIMEOUT_MS 30000u
#define BOOT_USB_FRAME_TIMEOUT_MS 5000u

typedef enum
{
    BOOT_USB_HELLO = 1,
    BOOT_USB_BEGIN = 2,
    BOOT_USB_WRITE = 3,
    BOOT_USB_END = 4,
    BOOT_USB_ABORT = 5,
    BOOT_USB_STATUS = 6,
    BOOT_USB_REBOOT = 7,
    BOOT_USB_ACK = 0x80,
    BOOT_USB_INFO = 0x81,
    BOOT_USB_NACK = 0x82,
    BOOT_USB_STATUS_REPLY = 0x83,
    BOOT_USB_UPDATE_OK = 0x84
} BootUSB_Command;

typedef enum
{
    BOOT_USB_OK = 0,
    BOOT_USB_ERR_FRAME_CRC,
    BOOT_USB_ERR_COMMAND,
    BOOT_USB_ERR_STATE,
    BOOT_USB_ERR_METADATA,
    BOOT_USB_ERR_PRODUCT,
    BOOT_USB_ERR_TARGET,
    BOOT_USB_ERR_OFFSET,
    BOOT_USB_ERR_ERASE,
    BOOT_USB_ERR_PROGRAM,
    BOOT_USB_ERR_PAYLOAD_CRC,
    BOOT_USB_ERR_COMMIT,
    BOOT_USB_ERR_TIMEOUT,
    BOOT_USB_ERR_ABORTED,
    BOOT_USB_ERR_VERSION,
    BOOT_USB_ERR_LENGTH,
    BOOT_USB_ERR_FLASH
} BootUSB_Error;

typedef struct
{
    /* Sedici campi u32 LE: configurazione target, granularita', versione, UID e motivo boot. */
    uint32_t fields[16];
} BootUSB_DeviceInfo;

typedef struct
{
    Update_Context *update;
    FirmwareTransfer_Context *transfer;
    BootUSB_DeviceInfo info;
    uint8_t frame[BOOT_USB_FRAME_SIZE];
    uint8_t reply[96];
    uint32_t count;
    uint32_t expected;
    uint32_t request_id;
    uint32_t last_activity;
    uint32_t last_byte;
    uint32_t reply_size;
    BootUSB_Error last_error;
    bool reboot;
} BootProtocol_Context;

void BootProtocol_Init(BootProtocol_Context *context, Update_Context *update, const BootUSB_DeviceInfo *info);
void BootProtocol_Poll(BootProtocol_Context *context);
void BootProtocol_BindTransfer(BootProtocol_Context *context, FirmwareTransfer_Context *transfer);
void BootProtocol_ResetSession(BootProtocol_Context *context);
bool BootProtocol_ShouldReboot(const BootProtocol_Context *context);
#endif
