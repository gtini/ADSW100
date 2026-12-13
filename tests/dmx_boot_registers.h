#ifndef TEST_STM32H743XX_H
#define TEST_STM32H743XX_H
#include <stdint.h>

typedef struct { uint32_t MODER, PUPDR, AFR[2]; } GPIO_TypeDef;
typedef struct { uint32_t RCC_FLAG, APB4ENR, RSR, AHB4ENR, D2CCIP2R, APB2ENR, APB2RSTR; } RCC_TypeDef;
typedef struct { uint32_t CR1; } PWR_TypeDef;
typedef struct { uint32_t CR1, CR2, CR3, BRR, ISR, RDR, ICR; } USART_TypeDef;
typedef struct
{
    uint32_t BKP3R, grant[23], BKP27R, BKP28R, BKP29R, BKP30R, BKP31R;
} RTC_TypeDef;
extern GPIO_TypeDef gpio_regs;
extern RCC_TypeDef rcc_regs;
extern RTC_TypeDef rtc_regs;
extern PWR_TypeDef pwr_regs;
extern USART_TypeDef usart_regs;
#define GPIOB (&gpio_regs)
#define RCC (&rcc_regs)
#define RTC (&rtc_regs)
#define RTC_BASE ((uintptr_t)RTC)
#define PWR (&pwr_regs)
#define USART1 (&usart_regs)
#define RCC_APB4ENR_RTCAPBEN 1u
#define PWR_CR1_DBP 1u
#define RCC_RSR_SFTRSTF 1u
#define RCC_AHB4ENR_GPIOBEN 1u
#define RCC_D2CCIP2R_USART16SEL 0x7u
#define RCC_D2CCIP2R_USART16SEL_Pos 0u
#define RCC_APB2ENR_USART1EN 1u
#define RCC_APB2RSTR_USART1RST 1u
#define USART_CR2_STOP_1 1u
#define USART_CR1_RE 1u
#define USART_CR1_UE 2u
#define USART_ISR_FE 1u
#define USART_ISR_NE 2u
#define USART_ISR_ORE 4u
#define USART_ISR_PE 8u
#define USART_ISR_RXNE_RXFNE 16u
#define USART_ICR_FECF USART_ISR_FE
#define USART_ICR_NECF USART_ISR_NE
#define USART_ICR_ORECF USART_ISR_ORE
#define USART_ICR_PECF USART_ISR_PE
#define __DSB() ((void)0)
#endif
