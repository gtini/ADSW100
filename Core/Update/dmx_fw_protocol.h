#ifndef DMX_FW_PROTOCOL_H
#define DMX_FW_PROTOCOL_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define DMX_FW_START_CODE 0x91u
#define DMX_FW_MAX_SLOTS 512u
#define DMX_FW_HEADER_SIZE 14u
#define DMX_FW_MAX_DATA 480u
#define DMX_FW_INITIATE 1u
#define DMX_FW_TRANSFER 2u
#define DMX_FW_FINALIZE 3u
#define DMX_FW_CANCEL 4u

/* Lo stesso parser viene compilato nei due domini senza riferimenti boot/application. */
#ifdef DMX_FW_BOOT
#define DmxFW_CRC16 BootDmxFW_CRC16
#define DmxFW_MessageLength BootDmxFW_MessageLength
#define DmxFW_Parse BootDmxFW_Parse
#endif

typedef struct
{
    uint32_t product_id;
    uint32_t image_size;
    uint32_t offset;
    uint16_t file_crc;
    uint16_t packet_crc;
    uint16_t data_length;
    uint8_t command;
    uint8_t session_id;
    uint8_t target_id;
    uint8_t reason;
    const uint8_t *descriptor;
    const uint8_t *data;
} DmxFW_Message;

/* Buffer e lunghezze escludono sempre lo Start Code. */
uint16_t DmxFW_CRC16(uint16_t crc, const uint8_t *data, size_t length);
uint16_t DmxFW_MessageLength(const uint8_t *slots, size_t available);
bool DmxFW_Parse(const uint8_t *slots, size_t length, DmxFW_Message *message);
#endif
