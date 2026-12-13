#include "boot_usb_protocol.h"
#include "boot_usb_cdc.h"
#include "boot_dmx.h"
#include "boot_request_stm32h743.h"
#include "crc32.h"
#include "dmx_fw_protocol.h"
#include "image_format.h"
#include "target_config.h"
#include "update_identity.h"
#include <assert.h>
#include <setjmp.h>
#include <stdio.h>
#include <string.h>

static const ImageValidation_Config config =
{
    ADSW_UPLOADER_PRODUCT_ID, ADSW_UPDATE_TARGET_ID, APP_START, APP_LIMIT,
    APP_VECTOR_OFFSET, APP_COMMIT_OFFSET, APP_COMMIT_SLOT_SIZE
};
static uint8_t flash[APP_LIMIT - APP_START], image[sizeof flash];
static uint8_t packet[BOOT_USB_FRAME_SIZE], response[96];
static uint32_t packet_len, packet_read, response_len, now;
static uint32_t operations, cut, erases, programs, size;
static bool torn, flash_fault;
static jmp_buf reset;
static Update_Context update;
static FirmwareTransfer_Context transport;
static BootProtocol_Context usb;
GPIO_TypeDef gpio_regs;
RCC_TypeDef rcc_regs;
RTC_TypeDef rtc_regs;
PWR_TypeDef pwr_regs;
USART_TypeDef usart_regs;

void BootUSB_Suspend(void) {}

static bool Allowed(uint32_t address, size_t length)
{
    return address >= APP_START && address < APP_LIMIT && length && length <= APP_LIMIT - address;
}

bool PlatformFlash_GetGeometry(PlatformFlash_Geometry *geometry)
{
    *geometry = (PlatformFlash_Geometry){APP_START, APP_LIMIT, TARGET_FLASH_PROGRAM_UNIT};
    return true;
}

bool PlatformFlash_GetEraseUnit(uint32_t address, PlatformFlash_Unit *unit)
{
    assert(Allowed(address, 1));
    *unit = (PlatformFlash_Unit){address & ~(TARGET_FLASH_ERASE_UNIT - 1u), TARGET_FLASH_ERASE_UNIT};
    return true;
}

bool PlatformFlash_EraseUnit(const PlatformFlash_Unit *unit)
{
    assert(Allowed(unit->address, unit->size) && unit->size == TARGET_FLASH_ERASE_UNIT);
    assert(unit->address % TARGET_FLASH_ERASE_UNIT == 0u);
    if (++erases == 1u)
    {
        assert(unit->address == APP_START);
    }
    bool interrupted = ++operations == cut;
    memset(flash + (unit->address - APP_START), 0xFF, interrupted && torn ? unit->size / 2u : unit->size);
    if (interrupted)
    {
        longjmp(reset, 1);
    }
    return true;
}

bool PlatformFlash_ProgramUnit(uint32_t address, const uint8_t *data, size_t length)
{
    assert(Allowed(address, length) && length == TARGET_FLASH_PROGRAM_UNIT && address % length == 0u);
    bool interrupted = ++operations == cut;
    uint8_t *dest = flash + (address - APP_START);
    ++programs;
    for (size_t i = 0u; i < (interrupted && torn ? length / 4u : length); ++i)
    {
        assert(dest[i] == 0xFFu);
        dest[i] = data[i];
    }
    if (interrupted)
    {
        longjmp(reset, 1);
    }
    return true;
}

bool PlatformFlash_Read(uint32_t address, uint8_t *data, size_t length)
{
    assert(Allowed(address, length));
    if (flash_fault)
    {
        return false;
    }
    memcpy(data, flash + (address - APP_START), length);
    return true;
}

PlatformFlash_Error PlatformFlash_GetLastError(void)
{
    return flash_fault ? PLATFORM_FLASH_HARDWARE : PLATFORM_FLASH_OK;
}

uint32_t PlatformFlash_GetHardwareFlags(void)
{
    return 0u;
}

bool ImagePlatform_Read(uint32_t address, uint8_t *data, size_t length)
{
    return PlatformFlash_Read(address, data, length);
}

bool ImagePlatform_ValidateVectors(uint32_t msp, uint32_t pc, uint32_t base, uint32_t length)
{
    return msp > 0x24000000u && msp <= 0x2407FFE0u && (msp & 7u) == 0u &&
           (pc & 1u) != 0u && pc - 1u >= base && pc - 1u - base < length - 1u;
}

bool BootUSB_ReadByte(uint8_t *byte)
{
    if (packet_read == packet_len)
    {
        return false;
    }
    *byte = packet[packet_read++];
    return true;
}

bool BootUSB_Send(const uint8_t *data, size_t length)
{
    assert(length <= sizeof response);
    memcpy(response, data, length);
    response_len = length;
    return true;
}

bool BootUSB_TxIdle(void)
{
    return true;
}

uint32_t BootUSB_Milliseconds(void)
{
    return now;
}

static void Put(uint8_t *data, uint32_t value)
{
    for (unsigned i = 0u; i < 4u; ++i)
    {
        data[i] = (uint8_t)(value >> (i * 8u));
    }
}

static void Request(uint8_t cmd, const uint8_t *data, uint16_t length, uint8_t expected)
{
    static uint32_t id;
    memcpy(packet, "SDU1", 4);
    packet[4] = 1u;
    packet[5] = cmd;
    packet[6] = (uint8_t)length;
    packet[7] = (uint8_t)(length >> 8);
    Put(packet + 8, ++id);
    if (length)
    {
        memcpy(packet + 12, data, length);
    }
    Put(packet + 12 + length, ImageCRC32_Calculate(packet, 12u + length));
    packet_len = 16u + length;
    packet_read = response_len = 0u;
    BootProtocol_Poll(&usb);
    BootProtocol_Poll(&usb);
    assert(response_len >= 16u && response[5] == expected && Image_ReadU32(response + 8) == id);
    assert(Image_ReadU32(response + response_len - 4u) == ImageCRC32_Calculate(response, response_len - 4u));
}

static bool Valid(void)
{
    ImageValidation_Result result;
    return ImageValidation_ValidateApplication(&config, &result);
}

static void Prepare(void)
{
    Update_Init(&update, &config);
    FirmwareTransfer_Init(&transport, &update);
    BootUSB_DeviceInfo info = {{ADSW_UPLOADER_PRODUCT_ID, ADSW_UPDATE_TARGET_ID}};
    BootProtocol_Init(&usb, &update, &info);
    BootProtocol_BindTransfer(&usb, &transport);
    erases = programs = operations = 0u;
}

static void Install(void)
{
    assert(Update_Begin(&update, image) == UPDATE_OK);
    for (uint32_t i = 0u; i < size;)
    {
        uint32_t n = size - i < 480u ? size - i : 480u;
        assert(Update_WriteBlock(&update, i, image + i, n) == UPDATE_OK);
        i += n;
    }
    assert(!Valid());
    assert(Update_Finalize(&update) == UPDATE_OK && Valid());
}

static void TestPowerCuts(void)
{
    Prepare();
    Install();
    uint32_t total = operations;
    assert(erases == 2u);
    for (unsigned mode = 0u; mode != 2u; ++mode)
    {
        for (unsigned point = 1u; point <= total; ++point)
        {
            Prepare();
            torn = mode != 0u;
            cut = point;
            if (setjmp(reset) == 0)
            {
                Install();
                assert(false);
            }
            cut = 0u;
            assert(Valid() == (!torn && point == total));
            Prepare();
            Install();
        }
    }
    printf("Reset simulati durante erase/program/commit: %u PASS\n", 2u * total);
}

static void TestUSB(void)
{
    Prepare();
    Request(BOOT_USB_HELLO, NULL, 0u, BOOT_USB_INFO);
    assert(Image_ReadU32(response + 12) == ADSW_UPLOADER_PRODUCT_ID);
    uint8_t wrong[64];
    memcpy(wrong, image, sizeof wrong);
    wrong[8] ^= 1u;
    Request(BOOT_USB_BEGIN, wrong, sizeof wrong, BOOT_USB_NACK);
    memcpy(wrong, image, sizeof wrong);
    Put(wrong + 12, ADSW_UPDATE_TARGET_ID + 1u);
    Put(wrong + 60, ImageCRC32_Calculate(wrong, 60u));
    Request(BOOT_USB_BEGIN, wrong, sizeof wrong, BOOT_USB_NACK);
    memcpy(wrong, image, sizeof wrong);
    Put(wrong + 16, BOOT_START);
    Put(wrong + 60, ImageCRC32_Calculate(wrong, 60u));
    Request(BOOT_USB_BEGIN, wrong, sizeof wrong, BOOT_USB_NACK);
    memcpy(wrong, image, sizeof wrong);
    Put(wrong + 24, 8u);
    Put(wrong + 60, ImageCRC32_Calculate(wrong, 60u));
    Request(BOOT_USB_BEGIN, wrong, sizeof wrong, BOOT_USB_NACK);
    assert(erases == 0u && Valid());
    Request(BOOT_USB_BEGIN, image, 64u, BOOT_USB_ACK);
    Request(BOOT_USB_BEGIN, image, 64u, BOOT_USB_ACK);
    assert(erases == 2u && !Valid());
    uint16_t crc = DmxFW_CRC16(0xFFFFu, image, size);
    assert(!FirmwareTransfer_Initiate(&transport, FIRMWARE_OWNER_DMX, 1u, size, crc, image, now));
    Request(BOOT_USB_END, NULL, 0u, BOOT_USB_NACK);
    uint8_t block[1028];
    Put(block, size - 1u);
    memset(block + 4, 0xFF, 8u);
    Request(BOOT_USB_WRITE, block, 12u, BOOT_USB_NACK);
    for (uint32_t i = 0u; i < size;)
    {
        unsigned n = size - i < 1024u ? size - i : 1024u;
        Put(block, i);
        memcpy(block + 4, image + i, n);
        Request(BOOT_USB_WRITE, block, n + 4u, BOOT_USB_ACK);
        unsigned previous = programs;
        Request(BOOT_USB_WRITE, block, n + 4u, BOOT_USB_ACK);
        assert(programs == previous && Image_ReadU32(response + 28) == i + n);
        i += n;
    }
    Request(BOOT_USB_END, NULL, 0u, BOOT_USB_UPDATE_OK);
    Request(BOOT_USB_END, NULL, 0u, BOOT_USB_UPDATE_OK);
    assert(Valid());
    Request(BOOT_USB_REBOOT, NULL, 0u, BOOT_USB_ACK);
    assert(BootProtocol_ShouldReboot(&usb));
    Prepare();
    Request(BOOT_USB_BEGIN, image, 64u, BOOT_USB_ACK);
    now += BOOT_USB_SESSION_TIMEOUT_MS;
    BootProtocol_Poll(&usb);
    assert(!Valid() && transport.owner == FIRMWARE_OWNER_NONE);
    puts("SDU1: handshakes, timeout, replay, commit e arbitraggio PASS");
}

static void TestDMX(void)
{
    Prepare();
    uint16_t crc = DmxFW_CRC16(0xFFFFu, image, size);
    assert(FirmwareTransfer_Initiate(&transport, FIRMWARE_OWNER_DMX, 1u, size, crc, image, now));
    assert(FirmwareTransfer_Initiate(&transport, FIRMWARE_OWNER_DMX, 1u, size, crc, image, now));
    assert(!FirmwareTransfer_Finalize(&transport, FIRMWARE_OWNER_DMX, 1u, size, crc, now));
    Request(BOOT_USB_ABORT, NULL, 0u, BOOT_USB_NACK);
    for (uint32_t i = 0u; i < size;)
    {
        uint16_t n = size - i < 480u ? size - i : 480u;
        FirmwareTransfer_Write(&transport, FIRMWARE_OWNER_DMX, 2u, i, image + i, n, 0u, now);
        assert(Update_GetStatus(&update).next_offset == i);
        FirmwareTransfer_Write(&transport, FIRMWARE_OWNER_DMX, 1u, i, image + i, n, 0u, now);
        i += n;
    }
    assert(!FirmwareTransfer_Finalize(&transport, FIRMWARE_OWNER_DMX, 1u, size, crc ^ 1u, now));
    assert(FirmwareTransfer_Finalize(&transport, FIRMWARE_OWNER_DMX, 1u, size, crc, now) && Valid());
    puts("DMX: sessioni, ordine, crc16, esclusione SDU1 e commit PASS");
}

static void PutBE(uint8_t *out, uint32_t value, unsigned bytes)
{
    while (bytes)
    {
        out[--bytes] = (uint8_t)value;
        value >>= 8;
    }
}

static bool Wire(BootDMX_Context *boot, uint8_t command, uint8_t session, uint8_t target,
                 uint32_t value, uint16_t auxiliary, const uint8_t *data, uint16_t data_size)
{
    uint8_t slots[DMX_FW_MAX_SLOTS] = {2u, 6u, 1u, 0u, 0u, 1u, 0u, command, session};
    uint16_t length = 22u + data_size;
    PutBE(slots + 3u, length, 2u);
    PutBE(slots + 9u, ADSW_UPLOADER_PRODUCT_ID, 4u);
    slots[13] = target;
    PutBE(slots + 14u, value, 4u);
    PutBE(slots + 18u, auxiliary, 2u);
    if (data_size) memcpy(slots + 20u, data, data_size);
    PutBE(slots + length - 2u, DmxFW_CRC16(0xFFFFu, slots, length - 2u), 2u);
    USART1->ISR = USART_ISR_FE;
    USART1->RDR = 0u;
    assert(!BootDMX_Poll(boot, &transport, now++));
    USART1->ISR = USART_ISR_RXNE_RXFNE;
    USART1->RDR = DMX_FW_START_CODE;
    assert(!BootDMX_Poll(boot, &transport, now));
    bool complete = false;
    for (unsigned i = 0u; i < length; ++i)
    {
        USART1->RDR = slots[i];
        complete |= BootDMX_Poll(boot, &transport, now);
    }
    ++now;
    return complete;
}

static bool WireInstall(BootDMX_Context *boot, uint8_t session, bool drop)
{
    uint16_t crc = DmxFW_CRC16(0xFFFFu, image, size);
    assert(!Wire(boot, DMX_FW_INITIATE, session, 1u, size, crc, image, 64u));
    for (uint32_t offset = 0; offset < size;)
    {
        uint16_t length = size - offset < 480u ? (uint16_t)(size - offset) : 480u;
        if (!drop || offset != 480u)
        {
            assert(!Wire(boot, DMX_FW_TRANSFER, session, 1u, offset, length, image + offset, length));
            if (!offset) assert(!Wire(boot, DMX_FW_TRANSFER, session, 1u, offset, length, image + offset, length));
        }
        offset += length;
    }
    return Wire(boot, DMX_FW_FINALIZE, session, 1u, size, crc, NULL, 0u);
}

static void TestWireBootDMX(void)
{
    BootDMX_Context boot = {0};
    assert(BootRequestTarget_Set(BOOT_DMX_REQUEST_MAGIC));
    RCC->RSR = RCC_RSR_SFTRSTF;
    assert(BootRequestTarget_Consume() == BOOT_DMX_REQUEST_MAGIC);
    assert(BootRequestTarget_Consume() == 0u);
    Prepare();
    BootDMX_Init(&boot, true);
    uint16_t crc = DmxFW_CRC16(0xFFFFu, image, size);
    assert(!Wire(&boot, DMX_FW_INITIATE, 7u, 2u, size, crc, image, 64u) && erases == 0u);
    assert(!Wire(&boot, DMX_FW_INITIATE, 0u, 1u, size, crc, image, 64u) && erases == 0u);
    assert(!Wire(&boot, DMX_FW_INITIATE, 7u, 1u, size + 8u, crc, image, 64u) && erases == 0u);
    image[59] ^= 1u;
    assert(!Wire(&boot, DMX_FW_INITIATE, 7u, 1u, size, crc, image, 64u) && erases == 0u);
    image[59] ^= 1u;
    assert(!WireInstall(&boot, 8u, true) && !Valid());
    now += BOOT_DMX_SESSION_TIMEOUT_MS;
    USART1->ISR = 0u;
    assert(!BootDMX_Poll(&boot, &transport, now) && BootDmxDiagnostic_Read() >> 28 == BOOT_DMX_RETRY);
    assert(transport.owner == FIRMWARE_OWNER_NONE);
    assert(WireInstall(&boot, 9u, false) && Valid());
    assert(BootDmxDiagnostic_Read() >> 28 == BOOT_DMX_COMPLETE);
    puts("DMX boot: INITIATE, identità, descriptor, duplicati e commit dopo nuova sessione PASS");
}

static void Load(const char *path)
{
    FILE *source = fopen(path, "rb");
    assert(source);
    size_t bytes = fread(image, 1u, sizeof image, source);
    assert(bytes >= 64u && !ferror(source) && fgetc(source) == EOF);
    assert(fclose(source) == 0);
    assert(ImageValidation_ValidateDescriptor(&config, image));
    size = APP_VECTOR_OFFSET + Image_ReadU32(image + 24u);
    assert(size <= bytes);
}

int main(int argc, char **argv)
{
    assert(argc == 3);
    Load(argv[1]);
    TestPowerCuts();
    TestUSB();
    TestDMX();
    TestWireBootDMX();
    Load(argv[2]);
    Prepare();
    Install();
    assert(memcmp(flash, image, size) == 0);
    flash_fault = true;
    assert(!Valid());
    flash_fault = false;
    flash[APP_VECTOR_OFFSET + 23u] ^= 1u;
    assert(!Valid());
    flash[APP_VECTOR_OFFSET + 23u] ^= 1u;
    /* Vettore di reset nel vettore, con tutti i CRC aggiornati. */
    Put(flash + APP_VECTOR_OFFSET + 4u, APP_START + APP_VECTOR_OFFSET + 9u);
    uint32_t payload_crc = ImageCRC32_Calculate(flash + APP_VECTOR_OFFSET, size - APP_VECTOR_OFFSET);
    Put(flash + 32, payload_crc);
    uint32_t descriptor_crc = ImageCRC32_Calculate(flash, 60u);
    Put(flash + 60, descriptor_crc);
    Put(flash + APP_COMMIT_OFFSET + 4u, descriptor_crc);
    Put(flash + APP_COMMIT_OFFSET + 8u, payload_crc);
    assert(!Valid());
    printf("Applicazione ARM: %u byte, %u settori, %u flash word PASS\n", size, erases, programs);
}
