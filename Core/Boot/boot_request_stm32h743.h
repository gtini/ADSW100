#ifndef BOOT_REQUEST_STM32H743_H
#define BOOT_REQUEST_STM32H743_H
#include "stm32h743xx.h"
#include <stdbool.h>
#define BOOT_REQUEST_MAGIC UINT32_C(0xB007CDC3)
#define BOOT_DMX_REQUEST_MAGIC UINT32_C(0xB007D4C4)

/* BKP30/31 riservati al reboot software: nessun legame con descriptor/commit Flash. */
static inline bool BootRequestTarget_Access(uint32_t *clock, uint32_t *protection)
{
    *clock = RCC->APB4ENR & RCC_APB4ENR_RTCAPBEN;
    *protection = PWR->CR1 & PWR_CR1_DBP;
    RCC->APB4ENR |= RCC_APB4ENR_RTCAPBEN;
    (void)RCC->APB4ENR;
    PWR->CR1 |= PWR_CR1_DBP;
    for (uint32_t count = 0u; count < 100000u; count++)
    {
        if ((PWR->CR1 & PWR_CR1_DBP) != 0u)
        {
            return true;
        }
    }
    return false;
}

static inline void BootRequestTarget_Restore(uint32_t clock, uint32_t protection)
{
    if (protection == 0u)
    {
        PWR->CR1 &= ~PWR_CR1_DBP;
    }
    if (clock == 0u)
    {
        RCC->APB4ENR &= ~RCC_APB4ENR_RTCAPBEN;
    }
}

static inline bool BootRequestTarget_Set(uint32_t marker)
{
    uint32_t clock, protection;
    if (!BootRequestTarget_Access(&clock, &protection))
    {
        BootRequestTarget_Restore(clock, protection);
        return false;
    }
    RTC->BKP30R = 0u;
    RTC->BKP31R = ~marker;
    __DSB();
    RTC->BKP30R = marker;
    __DSB();
    bool result = RTC->BKP30R == marker && RTC->BKP31R == ~marker;
    BootRequestTarget_Restore(clock, protection);
    return result;
}

static inline uint32_t BootRequestTarget_Consume(void)
{
    uint32_t clock, protection;
    if (!BootRequestTarget_Access(&clock, &protection))
    {
        BootRequestTarget_Restore(clock, protection);
        return 0u;
    }
    uint32_t marker = RTC->BKP30R;
    uint32_t result = (RCC->RSR & RCC_RSR_SFTRSTF) != 0u &&
                      (marker == BOOT_REQUEST_MAGIC || marker == BOOT_DMX_REQUEST_MAGIC) &&
                      RTC->BKP31R == ~marker ? marker : 0u;
    RTC->BKP30R = 0u;
    RTC->BKP31R = 0u;
    __DSB();
    BootRequestTarget_Restore(clock, protection);
    /* Non cancellare RSR: la diagnostica applicativa conserva il motivo originale del reset. */
    return result;
}

/* BKP29 conserva esclusivamente l'ultimo esito DMX per la diagnostica CDC. */
static inline void BootDmxDiagnostic_Record(uint32_t status)
{
    uint32_t clock, protection;
    if (BootRequestTarget_Access(&clock, &protection))
    {
        RTC->BKP29R = status;
        __DSB();
    }
    BootRequestTarget_Restore(clock, protection);
}

static inline uint32_t BootDmxDiagnostic_Read(void)
{
    uint32_t clock, protection;
    uint32_t status = 0u;
    if (BootRequestTarget_Access(&clock, &protection))
    {
        status = RTC->BKP29R;
    }
    BootRequestTarget_Restore(clock, protection);
    return status;
}
#endif
