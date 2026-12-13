#include "main.h"
#include "target_config.h"
#include "platform_boot.h"
#include "../Update/platform_flash.h"

#define FLASH_BUSY (FLASH_SR_BSY | FLASH_SR_WBNE | FLASH_SR_QW)
#define FLASH_ERRORS (FLASH_SR_WRPERR | FLASH_SR_PGSERR | FLASH_SR_STRBERR | \
                      FLASH_SR_INCERR | FLASH_SR_OPERR | FLASH_SR_RDPERR | FLASH_SR_RDSERR | \
                      FLASH_SR_SNECCERR | FLASH_SR_DBECCERR | FLASH_SR_CRCRDERR)

extern void Boot_JumpAssembly(uint32_t msp, uint32_t handler) __attribute__((noreturn));
extern bool Boot_ReadFlashWord(uint32_t address, uint32_t *value);
extern const uint8_t Boot_FlashLoad[], Boot_FlashReadFailed[];

static PlatformFlash_Error flash_error;
static uint32_t flash_flags;

static void LowOutputs(GPIO_TypeDef *port, uint32_t pins)
{
    uint32_t modes = 0u;
    uint32_t outputs = 0u;
    for (unsigned pin = 0u; pin < 16u; ++pin)
    {
        if ((pins & (1u << pin)) != 0u)
        {
            modes |= 3u << (pin * 2u);
            outputs |= 1u << (pin * 2u);
        }
    }
    port->BSRR = pins << 16;
    port->OTYPER &= ~pins;
    port->OSPEEDR &= ~modes;
    port->PUPDR &= ~modes;
    port->MODER = (port->MODER & ~modes) | outputs;
}

void BootPlatform_Init(void)
{
    SCB->VTOR = BOOT_START;
    RCC->AHB4ENR |= RCC_AHB4ENR_GPIOAEN | RCC_AHB4ENR_GPIOCEN |
                    RCC_AHB4ENR_GPIODEN | RCC_AHB4ENR_GPIOEEN;
    (void)RCC->AHB4ENR;

    /* Bobine basse prima di fissare PE4 basso. PD8 resta in RX. */
    LowOutputs(GPIOE, CH01_ON_Pin | CH01_OFF_Pin);
    LowOutputs(GPIOA, CH08_ON_Pin | CH08_OFF_Pin | CH07_OFF_Pin | CH09_ON_Pin);
    LowOutputs(GPIOC, CH05_OFF_Pin | CH06_ON_Pin | CH06_OFF_Pin | CH07_ON_Pin |
                      CH09_OFF_Pin | CH10_ON_Pin | CH10_OFF_Pin);
    LowOutputs(GPIOD, RDM_DIR_Pin | CH02_ON_Pin | CH02_OFF_Pin | CH03_ON_Pin |
                      CH03_OFF_Pin | CH04_ON_Pin | CH04_OFF_Pin | CH05_ON_Pin |
                      CH11_ON_Pin | CH11_OFF_Pin | CH12_ON_Pin | CH12_OFF_Pin);
    LowOutputs(GPIOE, RL_ENABLE_Pin);

    PWR->CR3 |= PWR_CR3_LDOEN;
    while ((PWR->CSR1 & PWR_CSR1_ACTVOSRDY) == 0u)
    {
        IWDG1->KR = 0xAAAAu;
    }
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0u;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
    __DSB();
    __ISB();
}

bool BootPlatform_FlashCompatible(void)
{
    return (DBGMCU->IDCODE & DBGMCU_IDCODE_DEV_ID_Msk) == TARGET_MCU_DEVICE_ID &&
           *(const volatile uint16_t *)FLASHSIZE_BASE == TARGET_FLASH_KIB &&
           (FLASH->OPTSR_CUR & FLASH_OPTSR_SWAP_BANK_OPT) == 0u;
}

void BootPlatform_Idle(void)
{
    for (;;)
    {
        IWDG1->KR = 0xAAAAu;
        __NOP();
    }
}

void BootPlatform_Jump(const ImageValidation_Result *image)
{
    SysTick->CTRL = 0u;
    SysTick->LOAD = 0u;
    SysTick->VAL = 0u;
    for (unsigned i = 0u; i < 8u; ++i)
    {
        NVIC->ICER[i] = UINT32_MAX;
        NVIC->ICPR[i] = UINT32_MAX;
    }
    SCB->ICSR = SCB_ICSR_PENDSTCLR_Msk | SCB_ICSR_PENDSVCLR_Msk;
    SCB->VTOR = image->vector_address;
    __DSB();
    __ISB();
    Boot_JumpAssembly(image->initial_msp, image->reset_handler);
}

/* Recupera soltanto il fault preciso del singolo LDR controllato in bank 2.
 * L'errata H743 rende BFAR inaffidabile in caso di ECC: uso PC, R0 e SR2. */
void BootPlatform_HandleHardFault(uint32_t *stack)
{
    uint32_t flags = FLASH->SR2;
    uint32_t cause = SCB->CFSR;
    if (stack[6] != (uint32_t)(uintptr_t)Boot_FlashLoad ||
        stack[0] < APP_START || stack[0] >= APP_LIMIT ||
        (flags & FLASH_SR_DBECCERR) == 0u || (cause & SCB_CFSR_PRECISERR_Msk) == 0u)
    {
        BootPlatform_Idle();
    }
    flash_flags = flags & FLASH_ERRORS;
    FLASH->CCR2 = FLASH_SR_DBECCERR;
    SCB->CFSR = cause;
    SCB->HFSR = SCB_HFSR_FORCED_Msk;
    stack[6] = (uint32_t)(uintptr_t)Boot_FlashReadFailed;
    __DSB();
    __ISB();
}

static bool Span(uint32_t address, size_t size)
{
    return address >= APP_START && address < APP_LIMIT && size != 0u && size <= APP_LIMIT - address;
}

static bool Fail(PlatformFlash_Error error)
{
    flash_error = error;
    return false;
}

PlatformFlash_Error PlatformFlash_GetLastError(void)
{
    return flash_error;
}

uint32_t PlatformFlash_GetHardwareFlags(void)
{
    return flash_flags;
}

bool PlatformFlash_GetGeometry(PlatformFlash_Geometry *geometry)
{
    flash_flags = 0u;
    if (geometry == NULL || !BootPlatform_FlashCompatible())
    {
        return Fail(PLATFORM_FLASH_BOUNDS);
    }
    *geometry = (PlatformFlash_Geometry){APP_START, APP_LIMIT, TARGET_FLASH_PROGRAM_UNIT};
    flash_error = PLATFORM_FLASH_OK;
    return true;
}

bool PlatformFlash_GetEraseUnit(uint32_t address, PlatformFlash_Unit *unit)
{
    if (unit == NULL || !Span(address, 1u))
    {
        return Fail(PLATFORM_FLASH_BOUNDS);
    }
    *unit = (PlatformFlash_Unit){address & ~(TARGET_FLASH_ERASE_UNIT - 1u), TARGET_FLASH_ERASE_UNIT};
    return true;
}

bool PlatformFlash_Read(uint32_t address, uint8_t *data, size_t length)
{
    if (data == NULL || !Span(address, length) || !BootPlatform_FlashCompatible())
    {
        return Fail(PLATFORM_FLASH_BOUNDS);
    }
    flash_flags = 0u;
    FLASH->CCR2 = FLASH_SR_SNECCERR | FLASH_SR_DBECCERR;
    while (length != 0u)
    {
        uint32_t word;
        unsigned lane = address & 3u;
        if (!Boot_ReadFlashWord(address - lane, &word))
        {
            return Fail(PLATFORM_FLASH_HARDWARE);
        }
        do
        {
            *data++ = (uint8_t)(word >> (8u * lane));
            ++address;
            --length;
        }
        while (++lane < 4u && length != 0u);
    }
    IWDG1->KR = 0xAAAAu;
    flash_flags = FLASH->SR2 & (FLASH_SR_SNECCERR | FLASH_SR_DBECCERR);
    if (flash_flags != 0u)
    {
        return Fail(PLATFORM_FLASH_HARDWARE);
    }
    flash_error = PLATFORM_FLASH_OK;
    return true;
}

bool ImagePlatform_Read(uint32_t address, uint8_t *data, size_t length)
{
    return PlatformFlash_Read(address, data, length);
}

bool ImagePlatform_ValidateVectors(uint32_t msp, uint32_t reset, uint32_t base, uint32_t size)
{
    uint32_t pc = reset & ~1u;
    return msp > 0x24000000u && msp <= 0x2407FFE0u && (msp & 7u) == 0u &&
           (reset & 1u) != 0u && pc >= base && pc - base < size - 1u;
}

/* Esecuzione e stack in bank 1/DTCM durante le operazioni sincrone su bank 2. */
static bool Execute(uint32_t address, const uint32_t *words)
{
    flash_flags = 0u;
    if (!BootPlatform_FlashCompatible() || __get_PRIMASK() == 0u ||
        __get_IPSR() != 0u || SCB->VTOR != BOOT_START || (FLASH->SR2 & FLASH_BUSY) != 0u ||
        (SCB->CCR & (SCB_CCR_IC_Msk | SCB_CCR_DC_Msk)) != 0u || (MPU->CTRL & MPU_CTRL_ENABLE_Msk) != 0u)
    {
        return Fail(PLATFORM_FLASH_CONTEXT);
    }
    if ((FLASH->CR2 & FLASH_CR_LOCK) != 0u)
    {
        FLASH->KEYR2 = 0x45670123u;
        FLASH->KEYR2 = 0xCDEF89ABu;
    }
    if ((FLASH->CR2 & FLASH_CR_LOCK) != 0u)
    {
        return Fail(PLATFORM_FLASH_HARDWARE);
    }
    FLASH->CCR2 = FLASH_ERRORS | FLASH_SR_EOP;
    FLASH->CR2 &= ~(FLASH_CR_PG | FLASH_CR_SER | FLASH_CR_BER | FLASH_CR_FW | FLASH_CR_SNB | FLASH_CR_PSIZE);
    FLASH->CR2 |= FLASH_CR_PSIZE_1;
    if (words == NULL)
    {
        uint32_t sector = (address - APP_START) / TARGET_FLASH_ERASE_UNIT;
        FLASH->CR2 |= FLASH_CR_SER | (sector << FLASH_CR_SNB_Pos);
        FLASH->CR2 |= FLASH_CR_START;
    }
    else
    {
        FLASH->CR2 |= FLASH_CR_PG;
        __DSB();
        volatile uint32_t *dest = (volatile uint32_t *)(uintptr_t)address;
        for (unsigned i = 0u; i < TARGET_FLASH_PROGRAM_UNIT / 4u; ++i)
        {
            dest[i] = words[i];
        }
    }
    __DSB();
    uint32_t start = DWT->CYCCNT;
    while ((FLASH->SR2 & FLASH_BUSY) != 0u)
    {
        IWDG1->KR = 0xAAAAu;
        if (DWT->CYCCNT - start >= 640000000u)
        {
            /* 10 s a HSI 64 MHz: riparti dal boot con BOOT/EEPROM intatti. */
            NVIC_SystemReset();
        }
    }
    flash_flags = FLASH->SR2 & FLASH_ERRORS;
    FLASH->CCR2 = FLASH_ERRORS | FLASH_SR_EOP;
    FLASH->CR2 &= ~(FLASH_CR_PG | FLASH_CR_SER | FLASH_CR_SNB);
    FLASH->CR2 |= FLASH_CR_LOCK;
    __DSB();
    __ISB();
    if (flash_flags != 0u)
    {
        return Fail(PLATFORM_FLASH_HARDWARE);
    }
    flash_error = PLATFORM_FLASH_OK;
    return true;
}

bool PlatformFlash_EraseUnit(const PlatformFlash_Unit *unit)
{
    if (unit == NULL || unit->size != TARGET_FLASH_ERASE_UNIT ||
        unit->address % TARGET_FLASH_ERASE_UNIT != 0u || !Span(unit->address, unit->size))
    {
        return Fail(PLATFORM_FLASH_BOUNDS);
    }
    if (!Execute(unit->address, NULL))
    {
        return false;
    }
    /* Verifica tutto il settore, compresi i flash word FF saltati dal motore. */
    uint8_t data[128];
    for (uint32_t offset = 0u; offset < unit->size; offset += sizeof data)
    {
        if (!PlatformFlash_Read(unit->address + offset, data, sizeof data))
        {
            return false;
        }
        for (unsigned i = 0u; i < sizeof data; ++i)
        {
            if (data[i] != 0xFFu)
            {
                return Fail(PLATFORM_FLASH_NOT_ERASED);
            }
        }
    }
    return true;
}

bool PlatformFlash_ProgramUnit(uint32_t address, const uint8_t *data, size_t length)
{
    if (data == NULL || length != TARGET_FLASH_PROGRAM_UNIT ||
        address % TARGET_FLASH_PROGRAM_UNIT != 0u || !Span(address, length))
    {
        return Fail(PLATFORM_FLASH_BOUNDS);
    }
    uint8_t verify[TARGET_FLASH_PROGRAM_UNIT];
    if (!PlatformFlash_Read(address, verify, sizeof verify))
    {
        return false;
    }
    uint32_t words[TARGET_FLASH_PROGRAM_UNIT / 4u] = {0u};
    for (unsigned i = 0u; i < sizeof verify; ++i)
    {
        if (verify[i] != 0xFFu)
        {
            return Fail(PLATFORM_FLASH_NOT_ERASED);
        }
        words[i / 4u] |= (uint32_t)data[i] << ((i & 3u) * 8u);
    }
    if (!Execute(address, words) || !PlatformFlash_Read(address, verify, sizeof verify))
    {
        return false;
    }
    for (unsigned i = 0u; i < sizeof verify; ++i)
    {
        if (verify[i] != data[i])
        {
            return Fail(PLATFORM_FLASH_HARDWARE);
        }
    }
    return true;
}
