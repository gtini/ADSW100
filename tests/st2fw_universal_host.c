#include "fw_uploader.h"
#include "st2fw_broadcast_tx.h"
#include "dmx_tx.h"
#include "image_format.h"
#include "../Core/Boot/firmware_transfer.h"
#include "../Core/Boot/boot_dmx.h"
#include "stm32h743xx.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static FILE *file;
static const void *sd_owner, *wire_owner;
static uint32_t clock_ms, tc, expected_offset, image_offset, transfer_count;
static const uint8_t *image;
static uint8_t reference[2U * 1024U * 1024U];
static uint16_t file_crc;
static uint8_t last_command;
static ST2FW_Metadata_t metadata;

static Update_Context update;
static FirmwareTransfer_Context receiver;
static bool drive_receiver, drop_packet, committed;
static uint8_t target_flash[sizeof reference];
static BootDMX_Context adsw_boot;
GPIO_TypeDef gpio_regs;
RCC_TypeDef rcc_regs;
RTC_TypeDef rtc_regs;
PWR_TypeDef pwr_regs;
USART_TypeDef usart_regs;
void BootUSB_Suspend(void) {}

static void ADSW_Receive(uint8_t start, const uint8_t *slots, uint16_t count)
{
    USART1->ISR = USART_ISR_FE;
    USART1->RDR = 0u;
    assert(!BootDMX_Poll(&adsw_boot, &receiver, clock_ms));
    USART1->ISR = USART_ISR_RXNE_RXFNE;
    USART1->RDR = start;
    assert(!BootDMX_Poll(&adsw_boot, &receiver, clock_ms));
    for (unsigned i = 0; i < count; ++i)
    {
        USART1->RDR = slots[i];
        committed |= BootDMX_Poll(&adsw_boot, &receiver, clock_ms);
    }
    USART1->ISR = 0u;
}

static bool in_app(uint32_t address, size_t size)
{
    return address >= metadata.app_start && address < metadata.app_limit &&
           size && size <= metadata.app_limit - address;
}
bool PlatformFlash_GetGeometry(PlatformFlash_Geometry *geometry)
{
    *geometry = (PlatformFlash_Geometry){metadata.app_start, metadata.app_limit, metadata.program_bytes};
    return true;
}
bool PlatformFlash_GetEraseUnit(uint32_t address, PlatformFlash_Unit *unit)
{
    uint32_t erase_bytes = metadata.mcu_family == 1 ? 0x20000 : 0x800;
    *unit = (PlatformFlash_Unit){address & ~(erase_bytes - 1), erase_bytes};
    return in_app(unit->address, unit->size);
}
bool PlatformFlash_EraseUnit(const PlatformFlash_Unit *unit)
{
    assert(in_app(unit->address, unit->size));
    memset(target_flash + (unit->address - metadata.app_start), 255, unit->size);
    return true;
}
bool PlatformFlash_ProgramUnit(uint32_t address, const uint8_t *input, size_t size)
{
    assert(in_app(address, size) && address % size == 0 && size == metadata.program_bytes);
    uint8_t *dest = target_flash + (address - metadata.app_start);
    for (size_t i = 0; i < size; ++i)
    {
        assert(dest[i] == 255);
        dest[i] = input[i];
    }
    return true;
}
bool PlatformFlash_Read(uint32_t address, uint8_t *data, size_t size)
{
    if (!in_app(address, size)) return false;
    memcpy(data, target_flash + (address - metadata.app_start), size);
    return true;
}
PlatformFlash_Error PlatformFlash_GetLastError(void) { return PLATFORM_FLASH_OK; }
uint32_t PlatformFlash_GetHardwareFlags(void) { return 0; }
bool ImagePlatform_Read(uint32_t address, uint8_t *data, size_t size)
{
    return PlatformFlash_Read(address, data, size);
}
bool ImagePlatform_ValidateVectors(uint32_t msp, uint32_t pc, uint32_t base, uint32_t size)
{
    return msp && !(msp & 7U) && (pc & 1U) && (pc & ~1U) >= base && (pc & ~1U) - base < size;
}

uint32_t HAL_GetTick(void) { return clock_ms; }
uint8_t SD_StorageIsMounted(void) { return 1; }
uint32_t SD_StorageGetGeneration(void) { return 1; }
SD_StorageResult_t SD_StorageLockLocal(const void *owner)
{
    assert(!sd_owner);
    sd_owner = owner;
    return SD_STORAGE_OK;
}
void SD_StorageUnlockLocal(const void *owner)
{
    assert(owner == sd_owner);
    sd_owner = NULL;
}
SD_StorageResult_t SD_StorageOpen(const char *path, SD_StorageHandle_t *handle)
{
    assert(!file);
    file = fopen(path, "rb");
    assert(file);
    *handle = 1;
    return SD_STORAGE_OK;
}
SD_StorageResult_t SD_StorageGetSize(SD_StorageHandle_t h, uint32_t *size)
{
    assert(h && file && fseek(file, 0, SEEK_END) == 0);
    *size = (uint32_t)ftell(file);
    rewind(file);
    return SD_STORAGE_OK;
}
SD_StorageResult_t SD_StorageSeek(SD_StorageHandle_t h, uint32_t offset)
{
    assert(h && file && fseek(file, offset, SEEK_SET) == 0);
    return SD_STORAGE_OK;
}
SD_StorageResult_t SD_StorageRead(SD_StorageHandle_t h, void *bytes, uint32_t requested, uint32_t *read)
{
    assert(h && file && requested <= 1024);
    *read = (uint32_t)fread(bytes, 1, requested, file);
    assert(!ferror(file));
    return SD_STORAGE_OK;
}
SD_StorageResult_t SD_StorageClose(SD_StorageHandle_t h)
{
    assert(h && file && !fclose(file));
    file = NULL;
    return SD_STORAGE_OK;
}

uint8_t DMX_TX_TestIsEnabled(void) { return 0; }
uint8_t DMX_TX_IsBusy(void) { return clock_ms < tc; }
DMX_TX_Result_t DMX_TX_GetLastError(void) { return DMX_TX_OK; }
DMX_TX_Result_t DMX_TX_Reserve(const void *owner)
{
    assert(!wire_owner);
    wire_owner = owner;
    return DMX_TX_OK;
}
void DMX_TX_Release(const void *owner)
{
    assert(owner == wire_owner);
    wire_owner = NULL;
}
DMX_TX_Result_t DMX_TX_SendReservedFrame(const void *owner, uint8_t start, const uint8_t *slots, uint16_t count)
{
    assert(start == 0x91 && wire_owner == owner && !DMX_TX_IsBusy());
    DmxFW_Message message;
    assert(DmxFW_Parse(slots, count, &message));
    assert(message.product_id == metadata.product_id && message.target_id == metadata.target_id);
    assert(message.session_id && message.session_id == FW_UploaderGetStatus()->session);
    bool real_boot = message.product_id == 96u && message.target_id == 1u;
    if (real_boot && !committed && !(drop_packet && message.command == DMX_FW_TRANSFER && transfer_count == 1u))
    {
        ADSW_Receive(start, slots, count);
    }
    switch (message.command)
    {
        case DMX_FW_INITIATE:
            assert(!expected_offset && message.image_size == metadata.canonical_size &&
                   message.file_crc == file_crc && memcmp(message.descriptor, image, 64) == 0);
            if (drive_receiver && !real_boot)
                assert(FirmwareTransfer_Initiate(&receiver, FIRMWARE_OWNER_DMX, message.session_id,
                                                 message.image_size, message.file_crc, message.descriptor, clock_ms));
            break;
        case DMX_FW_TRANSFER:
            assert(clock_ms - tc >= metadata.gap_ms && message.offset == expected_offset);
            assert(last_command == DMX_FW_TRANSFER ||
                   (last_command == DMX_FW_INITIATE && clock_ms - tc >= metadata.wait_ms));
            assert(message.data_length <= metadata.block_bytes);
            assert(memcmp(image + expected_offset, message.data, message.data_length) == 0);
            if (drive_receiver && !real_boot && (!drop_packet || transfer_count != 1))
                FirmwareTransfer_Write(&receiver, FIRMWARE_OWNER_DMX, message.session_id, message.offset,
                                       message.data, message.data_length, message.packet_crc, clock_ms);
            expected_offset += message.data_length;
            ++transfer_count;
            break;
        case DMX_FW_FINALIZE:
            assert(expected_offset == metadata.canonical_size && message.image_size == expected_offset &&
                   message.file_crc == file_crc);
            if (drive_receiver && !real_boot && last_command != DMX_FW_FINALIZE)
                committed = FirmwareTransfer_Finalize(&receiver, FIRMWARE_OWNER_DMX, message.session_id,
                                                      message.image_size, message.file_crc, clock_ms);
            break;
        default:
            assert(0);
    }
    last_command = message.command;
    tc = clock_ms + 25;
    return DMX_TX_OK;
}

static void test(const char *path, const char *expected)
{
    ST2FW_Parser_t parser = {0};
    ST2FW_Result_t code = ST2FW_Open(&parser, path);
    if (code == ST2FW_OK)
    {
        do { code = ST2FW_Validate(&parser); } while (code == ST2FW_MORE);
    }
    drop_packet = strcmp(expected, "DROP") == 0;
    assert(strcmp(ST2FW_ErrorName(code), drop_packet ? "OK" : expected) == 0);
    drive_receiver = committed = false;
    metadata = parser.metadata;
    assert(ST2FW_Close(&parser) == ST2FW_OK);
    if (code == ST2FW_OK)
    {
        image_offset = metadata.image_offset;
        FILE *source = fopen(path, "rb");
        assert(source && !fseek(source, image_offset, SEEK_SET));
        assert(fread(reference, 1, metadata.canonical_size, source) == metadata.canonical_size);
        fclose(source);
        image = reference;
        file_crc = DmxFW_CRC16(0xFFFF, image, metadata.canonical_size);
        /* Il motore ADSW richiede il flag versione. RSH7 usa il proprio validatore SDI1. */
        drive_receiver = Image_ReadU32(image + 36) == 1;
        if (drive_receiver)
        {
            memset(target_flash, 0xA5, sizeof target_flash);
            ImageValidation_Config config = {
                metadata.product_id, metadata.target_id, metadata.app_start, metadata.app_limit,
                metadata.vector_offset, metadata.commit_offset, metadata.commit_slot_size
            };
            Update_Init(&update, &config);
            FirmwareTransfer_Init(&receiver, &update);
            if (metadata.product_id == 96u && metadata.target_id == 1u)
            {
                memset(&adsw_boot, 0, sizeof adsw_boot);
                BootDMX_Init(&adsw_boot, true);
            }
        }
        assert(FW_UploaderSetPacing(5) == FW_OK);
    }
    expected_offset = transfer_count = last_command = 0;
    assert(FW_UploaderStart(path, 0) == FW_OK);
    for (unsigned i = 0; i < 300000 && FW_UploaderIsActive(); ++i)
    {
        FW_UploaderTask();
        ++clock_ms;
    }
    assert(!FW_UploaderIsActive() && !wire_owner && !sd_owner && !file);
    if (code == ST2FW_OK)
    {
        assert(FW_UploaderGetStatus()->phase == FW_COMPLETE && last_command == DMX_FW_FINALIZE);
        assert(transfer_count == (metadata.canonical_size + metadata.block_bytes - 1) / metadata.block_bytes);
        if (drive_receiver)
        {
            assert(committed == !drop_packet);
            ImageValidation_Result result;
            assert(ImageValidation_ValidateApplication(&update.config, &result) == committed);
            if (committed) assert(memcmp(target_flash, image, metadata.canonical_size) == 0);
            else puts("DMX: blocco perso, TX completo e immagine non commessa PASS");
        }
        printf("%s: product=%08lX target=%lu, %lu blocchi PASS\n", metadata.firmware_model,
               (unsigned long)metadata.product_id, (unsigned long)metadata.target_id,
               (unsigned long)transfer_count);
    }
    else
    {
        assert(FW_UploaderGetStatus()->phase == FW_ERROR && !last_command);
        printf("%s: rifiuto prima di INITIATE PASS\n", expected);
    }
}

int main(int argc, char **argv)
{
    assert(argc >= 3 && (argc & 1));
    for (int i = 1; i < argc; i += 2)
    {
        test(argv[i], argv[i + 1]);
    }
}
