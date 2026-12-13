#ifndef FIRMWARE_TRANSFER_H
#define FIRMWARE_TRANSFER_H
#include "../Update/update_engine.h"

typedef enum
{
    FIRMWARE_OWNER_NONE = 0,
    FIRMWARE_OWNER_USB,
    FIRMWARE_OWNER_DMX
} FirmwareTransfer_Owner;

typedef enum
{
    FIRMWARE_TRANSFER_IDLE = 0,
    FIRMWARE_TRANSFER_RECEIVING,
    FIRMWARE_TRANSFER_VERIFYING,
    FIRMWARE_TRANSFER_COMPLETE,
    FIRMWARE_TRANSFER_ERROR
} FirmwareTransfer_State;

typedef struct
{
    Update_Context *update;
    FirmwareTransfer_Owner owner;
    FirmwareTransfer_State state;
    uint32_t session_id;
    uint32_t image_size;
    uint32_t last_activity;
    uint32_t last_offset;
    uint16_t file_crc;
    uint16_t running_crc;
    uint16_t last_length;
    uint16_t last_packet_crc;
    uint8_t descriptor[64];
} FirmwareTransfer_Context;

void FirmwareTransfer_Init(FirmwareTransfer_Context *context, Update_Context *update);
bool FirmwareTransfer_Claim(FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner);
void FirmwareTransfer_Release(FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner);
bool FirmwareTransfer_Initiate(FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner, uint32_t session,
                               uint32_t size, uint16_t crc, const uint8_t descriptor[64], uint32_t now);
void FirmwareTransfer_Write(FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner, uint32_t session,
                            uint32_t offset, const uint8_t *data, uint16_t length, uint16_t packet_crc, uint32_t now);
bool FirmwareTransfer_Finalize(FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner, uint32_t session,
                               uint32_t size, uint16_t crc, uint32_t now);
void FirmwareTransfer_Cancel(FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner, uint32_t session);
void FirmwareTransfer_Poll(FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner, uint32_t now,
                           uint32_t timeout_ms);
#endif
