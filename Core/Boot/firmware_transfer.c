#include "firmware_transfer.h"
#include "../Update/dmx_fw_protocol.h"
#include "../Update/image_format.h"
#include <string.h>

/* Inizializza il proprietario comune; contesto privato, solo main boot. */
void FirmwareTransfer_Init(FirmwareTransfer_Context *context, Update_Context *update)
{
    memset(context, 0, sizeof(*context));
    context->update = update;
}


/* Riserva il motore a un trasporto; ritorna false se occupato. */
bool FirmwareTransfer_Claim(FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner)
{
    if (owner == FIRMWARE_OWNER_NONE || (context->owner != FIRMWARE_OWNER_NONE && context->owner != owner))
    {
        return false;
    }
    context->owner = owner;
    return true;
}


/* Rilascia soltanto la prenotazione del chiamante, senza operazioni Flash. */
void FirmwareTransfer_Release(FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner)
{
    if (context->owner == owner)
    {
        context->owner = FIRMWARE_OWNER_NONE;
    }
}


/* Confronta proprietario, sessione e stato prima di accettare dati. */
static bool Active(const FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner, uint32_t session)
{
    return owner != FIRMWARE_OWNER_NONE && context->owner == owner && context->session_id == session &&
           context->state == FIRMWARE_TRANSFER_RECEIVING;
}


/* Valida descriptor SDI1 e dimensione in byte prima dell'erase; INITIATE ripetuto e' idempotente. */
bool FirmwareTransfer_Initiate(FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner, uint32_t session,
                               uint32_t size, uint16_t crc, const uint8_t descriptor[64], uint32_t now)
{
    if (descriptor == NULL || owner == FIRMWARE_OWNER_NONE)
    {
        return false;
    }
    if (context->owner == owner)
    {
        bool same = Active(context, owner, session) && size == context->image_size && crc == context->file_crc &&
                    memcmp(descriptor, context->descriptor, 64u) == 0;
        if (same)
        {
            context->last_activity = now;
        }
        return same;
    }
    if (context->owner != FIRMWARE_OWNER_NONE ||
        !ImageValidation_ValidateDescriptor(&context->update->config, descriptor) ||
        size != context->update->config.vector_offset + Image_ReadU32(descriptor + 24))
    {
        return false;
    }
    FirmwareTransfer_Claim(context, owner);
    context->session_id = session;
    context->image_size = size;
    context->file_crc = crc;
    context->running_crc = 0xFFFFu;
    context->last_length = 0u;
    context->last_activity = now;
    memcpy(context->descriptor, descriptor, 64u);
    context->state =
        Update_Begin(context->update, descriptor) == UPDATE_OK ? FIRMWARE_TRANSFER_RECEIVING : FIRMWARE_TRANSFER_ERROR;
    return context->state == FIRMWARE_TRANSFER_RECEIVING;
}


/* Accetta offset ordinati in byte; il motore confronta esattamente i duplicati senza riprogrammare. */
void FirmwareTransfer_Write(FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner, uint32_t session,
                            uint32_t offset, const uint8_t *data, uint16_t length, uint16_t packet_crc, uint32_t now)
{
    if (!Active(context, owner, session) || data == NULL || length == 0u || length > context->image_size ||
        offset > context->image_size - length)
    {
        return;
    }
    uint32_t next = Update_GetStatus(context->update).next_offset;
    Update_Error error = Update_WriteBlock(context->update, offset, data, length);
    if (error == UPDATE_ERR_SEQUENCE)
    {
        return;
    }
    if (error != UPDATE_OK)
    {
        context->state = FIRMWARE_TRANSFER_ERROR;
        return;
    }
    if (offset == next)
    {
        context->running_crc = DmxFW_CRC16(context->running_crc, data, length);
    }
    context->last_offset = offset;
    context->last_length = length;
    context->last_packet_crc = packet_crc;
    context->last_activity = now;
}


/* Conclude solo a dimensione e CRC16 trasporto completi; CRC32 e commit competono al motore. */
bool FirmwareTransfer_Finalize(FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner, uint32_t session,
                               uint32_t size, uint16_t crc, uint32_t now)
{
    if (!Active(context, owner, session) || size != context->image_size || crc != context->file_crc ||
        Update_GetStatus(context->update).next_offset != size || context->running_crc != crc)
    {
        return false;
    }
    context->last_activity = now;
    context->state = FIRMWARE_TRANSFER_VERIFYING;
    context->state =
        Update_Finalize(context->update) == UPDATE_OK ? FIRMWARE_TRANSFER_COMPLETE : FIRMWARE_TRANSFER_ERROR;
    return context->state == FIRMWARE_TRANSFER_COMPLETE;
}


/* Annulla la sola sessione proprietaria; il precedente commit completo resta valido. */
void FirmwareTransfer_Cancel(FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner, uint32_t session)
{
    if (owner == FIRMWARE_OWNER_NONE || context->owner != owner || context->session_id != session)
    {
        return;
    }
    if (context->state == FIRMWARE_TRANSFER_COMPLETE || Update_Abort(context->update) == UPDATE_OK)
    {
        context->state = FIRMWARE_TRANSFER_IDLE;
    }
    else
    {
        context->state = FIRMWARE_TRANSFER_ERROR;
    }
    FirmwareTransfer_Release(context, owner);
}


/* Scade una sessione incompleta dopo timeout_ms; now e timeout in millisecondi unsigned. */
void FirmwareTransfer_Poll(FirmwareTransfer_Context *context, FirmwareTransfer_Owner owner, uint32_t now,
                           uint32_t timeout_ms)
{
    if (context->owner == owner && owner != FIRMWARE_OWNER_NONE && context->state != FIRMWARE_TRANSFER_COMPLETE &&
        now - context->last_activity >= timeout_ms)
    {
        FirmwareTransfer_Cancel(context, owner, context->session_id);
    }
}
