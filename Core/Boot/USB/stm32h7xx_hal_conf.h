#ifndef STM32H7XX_HAL_CONF_H
#define STM32H7XX_HAL_CONF_H
#include "stm32h743xx.h"
#define HAL_MODULE_ENABLED
#define HAL_PCD_MODULE_ENABLED
#define USE_HAL_PCD_REGISTER_CALLBACKS 0U
#define USE_HAL_HCD_REGISTER_CALLBACKS 0U
#define USE_RTOS 0U
#define HSE_VALUE 25000000U
#define HSI_VALUE 64000000U
#define CSI_VALUE 4000000U
#define HSI48_VALUE 48000000U
#define LSI_VALUE 32000U
#define LSE_VALUE 32768U
#define EXTERNAL_CLOCK_VALUE 12288000U
#define assert_param(expr) ((void)0U)
#include "stm32h7xx_hal_rcc.h"
#include "stm32h7xx_hal_gpio.h"
#include "stm32h7xx_hal_pcd.h"
#endif
