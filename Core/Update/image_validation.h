#ifndef IMAGE_VALIDATION_H
#define IMAGE_VALIDATION_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct
{
    uint32_t product_id;
    uint32_t target_id;
    uint32_t app_start;
    uint32_t app_limit;
    uint32_t vector_offset;
    uint32_t commit_offset;
    uint32_t commit_slot_size;
} ImageValidation_Config;

typedef struct
{
    uint32_t vector_address;
    uint32_t initial_msp;
    uint32_t reset_handler;
} ImageValidation_Result;

typedef enum
{
    IMAGE_VALID = 0,
    IMAGE_INVALID_METADATA,
    IMAGE_INVALID_COMMIT,
    IMAGE_INVALID_PADDING,
    IMAGE_INVALID_CRC,
    IMAGE_INVALID_VECTORS,
    IMAGE_READ_ERROR
} ImageValidation_Status;

bool ImageValidation_ValidateDescriptor(const ImageValidation_Config *config, const uint8_t descriptor[64]);
ImageValidation_Status ImageValidation_ValidatePending(const ImageValidation_Config *config,
                                                       ImageValidation_Result *result);

/* Il progetto collega direttamente il proprio adattatore, senza callback table. */
bool ImagePlatform_Read(uint32_t address, uint8_t *data, size_t length);
bool ImagePlatform_ValidateVectors(uint32_t msp, uint32_t reset_handler, uint32_t payload_address,
                                   uint32_t payload_size);
bool ImageValidation_ValidateApplication(const ImageValidation_Config *config, ImageValidation_Result *result);
#endif
