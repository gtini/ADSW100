#include "image_validation.h"
#include "image_format.h"
#include "crc32.h"
#include "../Boot/target_config.h"

/* Verifica padding FF in Flash con letture limitate; false include errori ECC/lettura. */
static bool CheckErased(uint32_t address, uint32_t size)
{
    uint8_t bytes[32];
    while (size != 0u)
    {
        uint32_t count = size < sizeof(bytes) ? size : sizeof(bytes);
        if (!ImagePlatform_Read(address, bytes, count))
        {
            return false;
        }
        for (uint32_t i = 0u; i < count; i++)
        {
            if (bytes[i] != 0xFFu)
            {
                return false;
            }
        }
        address += count;
        size -= count;
    }
    return true;
}


/* Valida64byte SDI1: identita, dimensioni, indirizzi, reserved e CRC32; nessun erase. */
bool ImageValidation_ValidateDescriptor(const ImageValidation_Config *config, const uint8_t descriptor[64])
{
    if (config == NULL || descriptor == NULL)
    {
        return false;
    }
    /* Validare prima la configurazione evita overflow anche su target futuri. */
    if (config->app_limit <= config->app_start)
    {
        return false;
    }
    uint32_t available = config->app_limit - config->app_start;
    if (config->vector_offset >= available || config->commit_offset < IMAGE_DESCRIPTOR_SIZE ||
        config->commit_offset > config->vector_offset || config->commit_slot_size < IMAGE_COMMIT_SIZE ||
        config->commit_slot_size > config->vector_offset - config->commit_offset)
    {
        return false;
    }
    uint32_t payload_size = Image_ReadU32(descriptor + 24);
    uint32_t descriptor_crc = Image_ReadU32(descriptor + 60);
    if (Image_ReadU32(descriptor) != IMAGE_MAGIC || Image_ReadU16(descriptor + 4) != IMAGE_FORMAT_VERSION ||
        Image_ReadU16(descriptor + 6) != IMAGE_DESCRIPTOR_SIZE || Image_ReadU32(descriptor + 8) != config->product_id ||
        Image_ReadU32(descriptor + 12) != config->target_id || Image_ReadU32(descriptor + 16) != config->app_start ||
        Image_ReadU32(descriptor + 20) != config->vector_offset ||
        Image_ReadU32(descriptor + SDI1_VERSION_FLAGS_OFFSET) != SDI1_FLAG_VERSION_MMmmpp ||
        (Image_ReadU32(descriptor + SDI1_FIRMWARE_VERSION_OFFSET) & 0xFF000000UL) != 0U ||
        Image_ReadU32(descriptor + 40) != config->commit_offset ||
        Image_ReadU32(descriptor + 44) != config->commit_slot_size || payload_size < APP_VECTOR_TABLE_BYTES + 2u ||
        payload_size > available - config->vector_offset ||
        ImageCRC32_Calculate(descriptor, IMAGE_DESCRIPTOR_CRC_OFFSET) != descriptor_crc)
    {
        return false;
    }
    for (unsigned i = 48u; i < 60u; i++)
    {
        if (descriptor[i] != 0xFFu)
        {
            return false;
        }
    }
    return true;
}


/* Verifica Flash completa con o senza commit; buffer limitato128byte, nessuna allocazione. */
static ImageValidation_Status Validate(const ImageValidation_Config *config, ImageValidation_Result *result,
                                       bool pending)
{
    uint8_t descriptor[IMAGE_DESCRIPTOR_SIZE];
    uint8_t commit[IMAGE_COMMIT_SIZE];
    uint8_t bytes[128];
    uint32_t state = UINT32_C(0xFFFFFFFF);
    /* La stessa validazione metadata viene usata prima dell'erase e dopo la scrittura. */
    if (config == NULL || result == NULL || config->app_limit <= config->app_start ||
        config->vector_offset >= config->app_limit - config->app_start ||
        config->commit_offset < IMAGE_DESCRIPTOR_SIZE || config->commit_offset > config->vector_offset ||
        config->commit_slot_size < IMAGE_COMMIT_SIZE ||
        config->commit_slot_size > config->vector_offset - config->commit_offset)
    {
        return IMAGE_INVALID_METADATA;
    }
    if (!ImagePlatform_Read(config->app_start + config->commit_offset, commit, sizeof(commit)))
    {
        return IMAGE_READ_ERROR;
    }
    if (!pending && Image_ReadU32(commit) != IMAGE_COMMIT_MAGIC)
    {
        return IMAGE_INVALID_COMMIT;
    }
    if (!ImagePlatform_Read(config->app_start, descriptor, sizeof(descriptor)))
    {
        return IMAGE_READ_ERROR;
    }
    if (!ImageValidation_ValidateDescriptor(config, descriptor))
    {
        return IMAGE_INVALID_METADATA;
    }
    uint32_t payload_size = Image_ReadU32(descriptor + 24);
    uint32_t payload_crc = Image_ReadU32(descriptor + 32);
    uint32_t descriptor_crc = Image_ReadU32(descriptor + 60);
    if (pending)
    {
        if (!CheckErased(config->app_start + config->commit_offset, config->commit_slot_size))
        {
            return IMAGE_INVALID_COMMIT;
        }
    }
    else if (Image_ReadU32(commit + 4) != descriptor_crc || Image_ReadU32(commit + 8) != payload_crc ||
             Image_ReadU32(commit + 12) != config->vector_offset + payload_size)
    {
        return IMAGE_INVALID_COMMIT;
    }
    if (!CheckErased(config->app_start + IMAGE_DESCRIPTOR_SIZE, config->commit_offset - IMAGE_DESCRIPTOR_SIZE) ||
        !CheckErased(config->app_start + config->commit_offset + IMAGE_COMMIT_SIZE,
                     config->vector_offset - config->commit_offset - IMAGE_COMMIT_SIZE))
    {
        return IMAGE_INVALID_PADDING;
    }
    uint32_t payload_address = config->app_start + config->vector_offset;
    for (uint32_t offset = 0u; offset < payload_size;)
    {
        uint32_t count = payload_size - offset;
        if (count > sizeof(bytes))
        {
            count = sizeof(bytes);
        }
        if (!ImagePlatform_Read(payload_address + offset, bytes, count))
        {
            return IMAGE_READ_ERROR;
        }
        state = ImageCRC32_Update(state, bytes, count);
        offset += count;
    }
    if ((state ^ UINT32_C(0xFFFFFFFF)) != payload_crc)
    {
        return IMAGE_INVALID_CRC;
    }
    if (!ImagePlatform_Read(payload_address, bytes, 8u))
    {
        return IMAGE_READ_ERROR;
    }
    result->vector_address = payload_address;
    result->initial_msp = Image_ReadU32(bytes);
    result->reset_handler = Image_ReadU32(bytes + 4);
    return (result->reset_handler & ~1u) >= payload_address + APP_VECTOR_TABLE_BYTES &&
           ImagePlatform_ValidateVectors(result->initial_msp, result->reset_handler, payload_address, payload_size)
               ? IMAGE_VALID
               : IMAGE_INVALID_VECTORS;
}


/* Valida descriptor, commit e payload completo prima del salto; false impedisce l'avvio. */
bool ImageValidation_ValidateApplication(const ImageValidation_Config *config, ImageValidation_Result *result)
{
    return Validate(config, result, false) == IMAGE_VALID;
}


/* Verifica tutta l'immagine Flash senza commit, durante finalize; ritorna lo stato preciso. */
ImageValidation_Status ImageValidation_ValidatePending(const ImageValidation_Config *config,
                                                       ImageValidation_Result *result)
{
    return Validate(config, result, true);
}
