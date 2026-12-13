#ifndef IMAGE_CRC32_H
#define IMAGE_CRC32_H
#include <stddef.h>
#include <stdint.h>
uint32_t ImageCRC32_Update(uint32_t state, const uint8_t *data, size_t length);
uint32_t ImageCRC32_Calculate(const uint8_t *data, size_t length);
#endif
