#include "dmx_fw_protocol.h"

/* Legge due byte big-endian dagli slot, senza accessi disallineati. */
static uint16_t ReadBE16(const uint8_t *data)
{
    return (uint16_t)((uint16_t)data[0] << 8) | data[1];
}


/* Legge quattro byte big-endian dagli slot, senza accessi disallineati. */
static uint32_t ReadBE32(const uint8_t *data)
{
    return ((uint32_t)data[0] << 24) | ((uint32_t)data[1] << 16) | ((uint32_t)data[2] << 8) | data[3];
}


/* Aggiorna CRC16 Modbus sul buffer di length byte, seed fornito dal chiamante. */
uint16_t DmxFW_CRC16(uint16_t crc, const uint8_t *data, size_t length)
{
    for (size_t i = 0u; i < length; i++)
    {
        crc ^= data[i];
        for (unsigned bit = 0u; bit < 8u; bit++)
        {
            crc = (uint16_t)((crc >> 1) ^ ((crc & 1u) ? 0xA001u : 0u));
        }
    }
    return crc;
}


/* Legge la lunghezza dichiarata dagli slot senza Start Code; zero per envelope incompatibile. */
uint16_t DmxFW_MessageLength(const uint8_t *slots, size_t available)
{
    if (slots == NULL || available < 5u || slots[0] != 0x02u || slots[1] != 0x06u || slots[2] != 0x01u)
    {
        return 0u;
    }
    uint16_t length = ReadBE16(slots + 3);
    return length >= DMX_FW_HEADER_SIZE + 2u && length <= DMX_FW_MAX_SLOTS ? length : 0u;
}


/* Valida envelope, comando, dimensioni e CRC16; i puntatori risultanti sono prestiti del buffer. */
bool DmxFW_Parse(const uint8_t *slots, size_t length, DmxFW_Message *message)
{
    if (message == NULL || DmxFW_MessageLength(slots, length) != length || length < DMX_FW_HEADER_SIZE + 2u ||
        slots[5] != 1u || slots[6] != 0u || DmxFW_CRC16(0xFFFFu, slots, length - 2u) != ReadBE16(slots + length - 2u))
    {
        return false;
    }
    uint8_t *bytes = (uint8_t *)message;
    for (size_t i = 0u; i < sizeof(*message); i++)
    {
        bytes[i] = 0u;
    }
    message->command = slots[7];
    message->session_id = slots[8];
    message->product_id = ReadBE32(slots + 9);
    message->target_id = slots[13];
    message->packet_crc = ReadBE16(slots + length - 2u);
    const uint8_t *specific = slots + DMX_FW_HEADER_SIZE;
    switch (message->command)
    {
    case DMX_FW_INITIATE:
        if (length != DMX_FW_HEADER_SIZE + 6u + 64u + 2u)
        {
            return false;
        }
        message->descriptor = specific + 6;
        /* Il descriptor resta un blob opaco; i campi esterni sono big-endian. */
        message->image_size = ReadBE32(specific);
        message->file_crc = ReadBE16(specific + 4);
        return true;
    case DMX_FW_TRANSFER:
        if (length < DMX_FW_HEADER_SIZE + 6u + 1u + 2u)
        {
            return false;
        }
        message->offset = ReadBE32(specific);
        message->data_length = ReadBE16(specific + 4);
        message->data = specific + 6;
        return message->data_length >= 1u && message->data_length <= DMX_FW_MAX_DATA &&
               length == DMX_FW_HEADER_SIZE + 6u + message->data_length + 2u;
    case DMX_FW_FINALIZE:
        if (length != DMX_FW_HEADER_SIZE + 6u + 2u)
        {
            return false;
        }
        message->image_size = ReadBE32(specific);
        message->file_crc = ReadBE16(specific + 4);
        return true;
    case DMX_FW_CANCEL:
        if (length != DMX_FW_HEADER_SIZE + 1u + 2u)
        {
            return false;
        }
        message->reason = specific[0];
        return true;
    default:
        return false;
    }
}
