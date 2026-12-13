#ifndef UPDATE_ENGINE_H
#define UPDATE_ENGINE_H

#include "image_validation.h"
#include "platform_flash.h"

/* Limite del buffer comune, non granularita' imposta al target. */
#define UPDATE_MAX_PROGRAM_UNIT 64u
#define UPDATE_MAX_COMMIT_SLOT 64u

typedef enum
{
    UPDATE_IDLE = 0,
    UPDATE_VALIDATING,
    UPDATE_ERASING,
    UPDATE_RECEIVING,
    UPDATE_VERIFYING,
    UPDATE_COMPLETE,
    UPDATE_ERROR
} Update_State;

typedef enum
{
    UPDATE_OK = 0,
    UPDATE_ERR_METADATA,
    UPDATE_ERR_BOUNDS,
    UPDATE_ERR_ERASE,
    UPDATE_ERR_PROGRAM,
    UPDATE_ERR_SEQUENCE,
    UPDATE_ERR_CRC,
    UPDATE_ERR_COMMIT,
    UPDATE_ERR_FLASH,
    UPDATE_ERR_VECTORS,
    UPDATE_ERR_PADDING
} Update_Error;

typedef struct
{
    Update_State state;
    Update_Error error;
    uint32_t received_bytes;
    uint32_t next_offset;
    uint32_t image_size;
    PlatformFlash_Error platform_error;
    uint32_t hardware_flags;
} Update_Status;

typedef struct
{
    ImageValidation_Config config;
    PlatformFlash_Geometry geometry;
    Update_Status status;
    uint8_t descriptor[64];
    uint8_t commit[UPDATE_MAX_COMMIT_SLOT];
    uint8_t buffer[UPDATE_MAX_PROGRAM_UNIT];
    uint32_t buffered;
    uint32_t physical_size;
    bool invalidated;
    bool commit_started;
} Update_Context;

/* Un solo proprietario, chiamate sincrone dal main boot; il backend maschera IRQ durante erase/program. */
void Update_Init(Update_Context *context, const ImageValidation_Config *config);
Update_Error Update_Begin(Update_Context *context, const uint8_t descriptor[64]);
/* Offset relativo ad SD_APP_BASE; si inviano image_size byte, senza il padding finale. */
Update_Error Update_WriteBlock(Update_Context *context, uint32_t offset, const uint8_t *data, size_t length);
Update_Error Update_Finalize(Update_Context *context);
Update_Error Update_Abort(Update_Context *context);
Update_Status Update_GetStatus(const Update_Context *context);
#endif
