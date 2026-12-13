#include "update_engine.h"
#include "image_format.h"

/* Verifica un intervallo non vuoto in byte dentro la partizione applicativa, senza overflow. */
static bool Span(const Update_Context *context, uint32_t address, uint32_t size)
{
    return address >= context->config.app_start && address < context->config.app_limit && size != 0u &&
           size <= context->config.app_limit - address;
}


/* Verifica che la pagina restituita dal backend resti interamente nell'applicazione. */
static bool EraseUnit(const Update_Context *context, uint32_t address, PlatformFlash_Unit *unit)
{
    return context->geometry.program_unit != 0u && PlatformFlash_GetEraseUnit(address, unit) &&
           Span(context, unit->address, unit->size) && unit->address <= address &&
           address - unit->address < unit->size && unit->address % context->geometry.program_unit == 0u &&
           unit->size % context->geometry.program_unit == 0u;
}


/* Registra errore motore e snapshot backend, lasciando il boot in recupero. */
static Update_Error Fail(Update_Context *context, Update_Error error)
{
    context->status.state = UPDATE_ERROR;
    context->status.error = error;
    context->status.platform_error = PlatformFlash_GetLastError();
    context->status.hardware_flags = PlatformFlash_GetHardwareFlags();
    return error;
}


/* Verifica che tutti i byte dell'intervallo siano FF, con buffer limitato. */
static bool Erased(uint32_t address, uint32_t size)
{
    uint8_t bytes[32];
    while (size != 0u)
    {
        uint32_t count = size < sizeof(bytes) ? size : sizeof(bytes);
        if (!PlatformFlash_Read(address, bytes, count))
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


/* Codifica value in quattro byte little-endian nel buffer chiamante. */
static void PutU32(uint8_t *bytes, uint32_t value)
{
    for (unsigned i = 0u; i < 4u; i++)
    {
        bytes[i] = (uint8_t)(value >> (i * 8u));
    }
}


/* Inizializza il motore con identita e limiti immutabili; nessuna scrittura Flash. */
void Update_Init(Update_Context *context, const ImageValidation_Config *config)
{
    /* Nessuna inizializzazione ha effetti sulla Flash o sull'immagine precedente. */
    uint8_t *bytes = (uint8_t *)context;
    for (size_t i = 0u; i < sizeof(*context); i++)
    {
        bytes[i] = 0u;
    }
    context->config = *config;
}


/* Valida SDI1 e tutta la geometria prima dell'erase; invalida il commit nella prima pagina. */
Update_Error Update_Begin(Update_Context *context, const uint8_t descriptor[64])
{
    /* Un nuovo tentativo e' ammesso dopo errore/abort, mai durante una sessione attiva. */
    if (context->status.state == UPDATE_RECEIVING || context->status.state == UPDATE_VERIFYING ||
        context->status.state == UPDATE_ERASING || context->status.state == UPDATE_VALIDATING)
    {
        return UPDATE_ERR_SEQUENCE;
    }
    context->status.state = UPDATE_VALIDATING;
    context->status.error = UPDATE_OK;
    context->status.received_bytes = 0u;
    context->status.next_offset = 0u;
    context->status.image_size = 0u;
    context->status.platform_error = PLATFORM_FLASH_OK;
    context->status.hardware_flags = 0u;
    context->buffered = 0u;
    /* Conservare invalidated/commit_started finche' il nuovo erase non riesce. */
    if (!ImageValidation_ValidateDescriptor(&context->config, descriptor))
    {
        return Fail(context, UPDATE_ERR_METADATA);
    }
    if (!PlatformFlash_GetGeometry(&context->geometry))
    {
        return Fail(context, UPDATE_ERR_FLASH);
    }
    uint32_t unit_size = context->geometry.program_unit;
    if (context->geometry.app_start != context->config.app_start ||
        context->geometry.app_limit != context->config.app_limit || unit_size == 0u ||
        unit_size > UPDATE_MAX_PROGRAM_UNIT || context->config.app_start % unit_size != 0u ||
        context->config.commit_offset % unit_size != 0u || context->config.commit_slot_size % unit_size != 0u ||
        context->config.commit_slot_size > UPDATE_MAX_COMMIT_SLOT)
    {
        return Fail(context, UPDATE_ERR_BOUNDS);
    }
    uint32_t image_size = context->config.vector_offset + Image_ReadU32(descriptor + 24);
    uint32_t padding = (unit_size - image_size % unit_size) % unit_size;
    if (padding > context->config.app_limit - context->config.app_start - image_size)
    {
        return Fail(context, UPDATE_ERR_BOUNDS);
    }
    context->status.image_size = image_size;
    context->physical_size = image_size + padding;
    PlatformFlash_Unit first;
    uint32_t commit_address = context->config.app_start + context->config.commit_offset;
    if (!EraseUnit(context, commit_address, &first) ||
        context->config.commit_slot_size > first.size - (commit_address - first.address))
    {
        return Fail(context, UPDATE_ERR_BOUNDS);
    }
    /* Preflight di TUTTE le erase-unit: nessun errore di geometria deve cancellare dati. */
    uint32_t end = context->config.app_start + context->physical_size;
    for (uint32_t cursor = context->config.app_start; cursor < end;)
    {
        PlatformFlash_Unit unit;
        if (!EraseUnit(context, cursor, &unit))
        {
            return Fail(context, UPDATE_ERR_BOUNDS);
        }
        cursor = unit.address + unit.size;
    }
    for (uint32_t i = 0u; i < IMAGE_DESCRIPTOR_SIZE; i++)
    {
        context->descriptor[i] = descriptor[i];
    }
    for (uint32_t i = 0u; i < context->config.commit_slot_size; i++)
    {
        context->commit[i] = 0xFFu;
    }
    PutU32(context->commit, IMAGE_COMMIT_MAGIC);
    PutU32(context->commit + 4, Image_ReadU32(descriptor + 60));
    PutU32(context->commit + 8, Image_ReadU32(descriptor + 32));
    PutU32(context->commit + 12, image_size);
    context->status.state = UPDATE_ERASING;
    /* L'erase del settore commit e' SEMPRE la prima operazione irreversibile. */
    context->invalidated = true;
    if (!PlatformFlash_EraseUnit(&first))
    {
        return Fail(context, UPDATE_ERR_ERASE);
    }
    context->commit_started = false;
    if (!Erased(commit_address, context->config.commit_slot_size))
    {
        return Fail(context, UPDATE_ERR_COMMIT);
    }
    for (uint32_t cursor = context->config.app_start; cursor < end;)
    {
        PlatformFlash_Unit unit;
        if (!EraseUnit(context, cursor, &unit))
        {
            return Fail(context, UPDATE_ERR_BOUNDS);
        }
        if (unit.address != first.address && !PlatformFlash_EraseUnit(&unit))
        {
            return Fail(context, UPDATE_ERR_ERASE);
        }
        cursor = unit.address + unit.size;
    }
    context->status.state = UPDATE_RECEIVING;
    return UPDATE_OK;
}


/* Programma una sola unita fisica; i byte FF non consumano una double-word ECC. */
static bool Program(Update_Context *context, uint32_t offset, const uint8_t *data)
{
    uint32_t size = context->geometry.program_unit;
    uint32_t address = context->config.app_start + offset;
    if (!Span(context, address, size))
    {
        return false;
    }
    /* Gli FF restano deterministici grazie all'erase, senza consumare un flash word ECC. */
    bool erased = true;
    for (uint32_t i = 0u; i < size; i++)
    {
        erased = erased && data[i] == 0xFFu;
    }
    return erased || PlatformFlash_ProgramUnit(address, data, size);
}


/* Accetta offset e lunghezze in byte; confronta duplicati, filtra metadata e conserva commit in RAM. */
Update_Error Update_WriteBlock(Update_Context *context, uint32_t offset, const uint8_t *data, size_t length)
{
    /* Una ritrasmissione gia' accettata deve coincidere byte per byte, anche nel buffer parziale. */
    if (context->status.state == UPDATE_RECEIVING && data != NULL && length != 0u &&
        offset < context->status.next_offset && length <= context->status.next_offset - offset)
    {
        uint32_t buffered_start = context->status.next_offset - context->buffered;
        for (size_t i = 0u; i < length; i++)
        {
            uint32_t position = offset + (uint32_t)i;
            uint8_t expected;
            if (position >= context->config.commit_offset &&
                position < context->config.commit_offset + context->config.commit_slot_size)
            {
                expected = context->commit[position - context->config.commit_offset];
            }
            else if (position >= buffered_start)
            {
                expected = context->buffer[position - buffered_start];
            }
            else if (!PlatformFlash_Read(context->config.app_start + position, &expected, 1u))
            {
                return Fail(context, UPDATE_ERR_FLASH);
            }
            if (expected != data[i])
            {
                return UPDATE_ERR_SEQUENCE;
            }
        }
        return UPDATE_OK;
    }
    if (context->status.state != UPDATE_RECEIVING || offset != context->status.next_offset ||
        (data == NULL && length != 0u) || length > context->status.image_size - context->status.next_offset)
    {
        /* Nessun byte consumato: il transport puo' ritentare dall'offset atteso. */
        context->status.error = UPDATE_ERR_SEQUENCE;
        return UPDATE_ERR_SEQUENCE;
    }
    context->status.error = UPDATE_OK;
    uint32_t slot_end = context->config.commit_offset + context->config.commit_slot_size;
    for (size_t i = 0u; i < length; i++)
    {
        uint32_t position = context->status.next_offset;
        uint8_t value = data[i];
        if (position < IMAGE_DESCRIPTOR_SIZE && value != context->descriptor[position])
        {
            return Fail(context, UPDATE_ERR_METADATA);
        }
        if (position >= context->config.commit_offset && position < slot_end &&
            value != context->commit[position - context->config.commit_offset])
        {
            return Fail(context, UPDATE_ERR_COMMIT);
        }
        if (position >= IMAGE_DESCRIPTOR_SIZE && position < context->config.vector_offset &&
            !(position >= context->config.commit_offset && position < slot_end) && value != 0xFFu)
        {
            return Fail(context, UPDATE_ERR_PADDING);
        }
        context->buffer[context->buffered++] = value;
        context->status.next_offset++;
        context->status.received_bytes++;
        if (context->buffered == context->geometry.program_unit)
        {
            uint32_t start = context->status.next_offset - context->buffered;
            /* Lo slot commit comprende unit intere e rimane completamente cancellato. */
            if (!(start >= context->config.commit_offset && start < slot_end) &&
                !Program(context, start, context->buffer))
            {
                return Fail(context, UPDATE_ERR_PROGRAM);
            }
            context->buffered = 0u;
        }
    }
    return UPDATE_OK;
}


/* Annulla un trasferimento incompleto; una verifica gia conclusa conserva l'immagine valida. */
Update_Error Update_Abort(Update_Context *context)
{
    if (context->status.state == UPDATE_COMPLETE)
    {
        context->invalidated = false;
        context->commit_started = false;
        context->status.state = UPDATE_IDLE;
        return UPDATE_OK;
    }
    /* Prima di Begin non esiste un update da invalidare: l'immagine precedente resta intatta. */
    if (context->invalidated || context->commit_started)
    {
        uint32_t address = context->config.app_start + context->config.commit_offset;
        if (context->commit_started || !Erased(address, context->config.commit_slot_size))
        {
            PlatformFlash_Unit unit;
            if (!EraseUnit(context, address, &unit) || !PlatformFlash_EraseUnit(&unit) ||
                !Erased(address, context->config.commit_slot_size))
            {
                return Fail(context, UPDATE_ERR_FLASH);
            }
        }
    }
    context->commit_started = false;
    context->buffered = 0u;
    context->status.state = UPDATE_IDLE;
    context->status.error = UPDATE_OK;
    return UPDATE_OK;
}


/* Invalida un commit ambiguo dopo errore, conservando la diagnostica originale. */
static Update_Error CommitFailure(Update_Context *context)
{
    /* Un errore di readback non deve lasciare un commit ambiguo. */
    PlatformFlash_Error platform_error = PlatformFlash_GetLastError();
    uint32_t hardware_flags = PlatformFlash_GetHardwareFlags();
    if (Update_Abort(context) != UPDATE_OK)
    {
        return UPDATE_ERR_FLASH;
    }
    Update_Error error = Fail(context, UPDATE_ERR_COMMIT);
    context->status.platform_error = platform_error;
    context->status.hardware_flags = hardware_flags;
    return error;
}


/* Verifica payload, padding, vettori e CRC32 prima di scrivere il magic commit per ultimo. */
Update_Error Update_Finalize(Update_Context *context)
{
    if (context->status.state != UPDATE_RECEIVING || context->status.next_offset != context->status.image_size)
    {
        context->status.error = UPDATE_ERR_SEQUENCE;
        return UPDATE_ERR_SEQUENCE;
    }
    context->status.state = UPDATE_VERIFYING;
    if (context->buffered != 0u)
    {
        uint32_t start = context->status.next_offset - context->buffered;
        while (context->buffered < context->geometry.program_unit)
        {
            context->buffer[context->buffered++] = 0xFFu;
        }
        if (!Program(context, start, context->buffer))
        {
            return Fail(context, UPDATE_ERR_PROGRAM);
        }
        context->buffered = 0u;
    }
    uint8_t descriptor[IMAGE_DESCRIPTOR_SIZE];
    if (!PlatformFlash_Read(context->config.app_start, descriptor, sizeof(descriptor)))
    {
        return Fail(context, UPDATE_ERR_FLASH);
    }
    for (uint32_t i = 0u; i < sizeof(descriptor); i++)
    {
        if (descriptor[i] != context->descriptor[i])
        {
            return Fail(context, UPDATE_ERR_METADATA);
        }
    }
    ImageValidation_Result image;
    ImageValidation_Status status = ImageValidation_ValidatePending(&context->config, &image);
    if (status != IMAGE_VALID)
    {
        Update_Error error = UPDATE_ERR_METADATA;
        if (status == IMAGE_READ_ERROR)
        {
            error = UPDATE_ERR_FLASH;
        }
        if (status == IMAGE_INVALID_COMMIT)
        {
            error = UPDATE_ERR_COMMIT;
        }
        if (status == IMAGE_INVALID_PADDING)
        {
            error = UPDATE_ERR_PADDING;
        }
        if (status == IMAGE_INVALID_CRC)
        {
            error = UPDATE_ERR_CRC;
        }
        if (status == IMAGE_INVALID_VECTORS)
        {
            error = UPDATE_ERR_VECTORS;
        }
        if (PlatformFlash_GetLastError() != PLATFORM_FLASH_OK)
        {
            error = UPDATE_ERR_FLASH;
        }
        return Fail(context, error);
    }
    if (!Erased(context->config.app_start + context->status.image_size,
                context->physical_size - context->status.image_size))
    {
        return Fail(context, UPDATE_ERR_PADDING);
    }
    context->commit_started = true;
    /* Su target con piu' unit per commit, il magic viene pubblicato nell'ultima scrittura. */
    for (uint32_t remaining = context->config.commit_slot_size; remaining != 0u;)
    {
        remaining -= context->geometry.program_unit;
        if (!Program(context, context->config.commit_offset + remaining, context->commit + remaining))
        {
            return CommitFailure(context);
        }
    }
    uint8_t commit[UPDATE_MAX_COMMIT_SLOT];
    if (!PlatformFlash_Read(context->config.app_start + context->config.commit_offset, commit,
                            context->config.commit_slot_size))
    {
        return CommitFailure(context);
    }
    for (uint32_t i = 0u; i < context->config.commit_slot_size; i++)
    {
        if (commit[i] != context->commit[i])
        {
            return CommitFailure(context);
        }
    }
    context->invalidated = false;
    context->commit_started = false;
    context->status.state = UPDATE_COMPLETE;
    context->status.error = UPDATE_OK;
    return UPDATE_OK;
}


/* Restituisce uno snapshot per valore; chiamare nel main proprietario del motore. */
Update_Status Update_GetStatus(const Update_Context *context)
{
    return context->status;
}
