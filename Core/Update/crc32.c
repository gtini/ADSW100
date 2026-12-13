#include "crc32.h"

/* Aggiorna CRC32 ISO-HDLC sul buffer di length byte, senza XOR finale. */
uint32_t ImageCRC32_Update(uint32_t state, const uint8_t *data, size_t length)
{
    while (length-- != 0u)
    {
        state ^= *data++;
        for (unsigned bit = 0u; bit < 8u; bit++)
        {
            state = (state >> 1) ^ ((0u - (state & 1u)) & UINT32_C(0xEDB88320));
        }
    }
    return state;
}


/* Calcola CRC32 ISO-HDLC completo, inizializzazione e XOR finale FFFFFFFF. */
uint32_t ImageCRC32_Calculate(const uint8_t *data, size_t length)
{
    return ImageCRC32_Update(UINT32_C(0xFFFFFFFF), data, length) ^ UINT32_C(0xFFFFFFFF);
}
