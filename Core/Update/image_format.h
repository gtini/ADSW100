#ifndef IMAGE_FORMAT_H
#define IMAGE_FORMAT_H

#include <stdint.h>

/* I campi on-flash sono byte little-endian, indipendenti dal packing C. */
#define IMAGE_MAGIC UINT32_C(0x31494453)
#define IMAGE_FORMAT_VERSION 1u
#define IMAGE_DESCRIPTOR_SIZE 64u
#define IMAGE_COMMIT_MAGIC UINT32_C(0x31434453)
#define IMAGE_COMMIT_SIZE 16u
#define IMAGE_DESCRIPTOR_CRC_OFFSET 60u
#define SDI1_FLAG_VERSION_MMmmpp (1UL << 0)
#define SDI1_VERSION_FLAGS_OFFSET 36U
#define SDI1_FIRMWARE_VERSION_OFFSET 28U

/* Legge quattro byte little-endian, senza vincoli di allineamento. */
static inline uint32_t Image_ReadU32(const uint8_t *data)
{
    return (uint32_t)data[0] | ((uint32_t)data[1] << 8) | ((uint32_t)data[2] << 16) | ((uint32_t)data[3] << 24);
}

/* Legge due byte little-endian, senza vincoli di allineamento. */
static inline uint16_t Image_ReadU16(const uint8_t *data)
{
    return (uint16_t)((uint16_t)data[0] | ((uint16_t)data[1] << 8));
}

#endif
