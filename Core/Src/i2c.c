/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file    i2c.c
  * @brief   This file provides code for the configuration
  *          of the I2C instances.
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2025 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include "i2c.h"

/* USER CODE BEGIN 0 */
#if defined(ADSW_I2C_BOOT_RECOVERY)
#include <stdio.h>
#define BOOT_SCL GPIO_PIN_6
#define BOOT_SDA GPIO_PIN_7
#define BOOT_PINS (BOOT_SCL | BOOT_SDA)

static uint32_t boot_cycles_per_us;
static unsigned boot_bus_entry, boot_bus_after, boot_bus_pulses, boot_bus_reset;
static bool boot_bus_clear_ok, boot_bus_stop_ok;
static const char *boot_bus_result = "pending";

/* Main, prima dei client I2C. Microsecondi a SystemCoreClock; limite anche
   se il contatore non avanza. Le attese coprono i minimi Standard-mode. */
static bool BootBusWait(unsigned us)
{
    uint32_t start = DWT->CYCCNT;
    uint32_t cycles = boot_cycles_per_us * us;
    for (uint32_t remaining = cycles; remaining != 0; --remaining)
    {
        if ((uint32_t)(DWT->CYCCNT - start) >= cycles) return true;
    }
    return false;
}

static unsigned BootBusLevels(void)
{
    return (GPIOB->IDR & BOOT_PINS) >> 6;
}

static bool BootBusClockHigh(void)
{
    uint32_t start = DWT->CYCCNT;
    uint32_t cycles = boot_cycles_per_us * 100u;
    for (uint32_t remaining = cycles; remaining != 0; --remaining)
    {
        if (BootBusLevels() & 1u) return true;
        if ((uint32_t)(DWT->CYCCNT - start) >= cycles) break;
    }
    return false;
}

/* SDA resta rilasciata durante i clock. Un ricevitore interrotto può comunque
   interpretare questi fronti e lo STOP come prosecuzione della transazione. */
static const char *BootBusClear(void)
{
    if (boot_bus_entry == 3u) return "idle";
    if (!(boot_bus_entry & 1u)) return "scl-low";
    while (boot_bus_pulses < 9u)
    {
        HAL_GPIO_WritePin(GPIOB, BOOT_SCL, GPIO_PIN_RESET);
        if (!BootBusWait(5)) return "timer";
        if (BootBusLevels() & 1u) return "scl-drive";
        HAL_GPIO_WritePin(GPIOB, BOOT_SCL, GPIO_PIN_SET);
        if (!BootBusClockHigh()) return "scl-low";
        ++boot_bus_pulses;
        if (!BootBusWait(5)) return "timer";
        if (BootBusLevels() == 3u)
        {
            /* Anche la preparazione dello STOP ha un fronte SCL. Non
               superare nove fronti totali se SDA si libera al nono. */
            if (boot_bus_pulses == 9u) return "stop-budget";
            /* Prepara SDA bassa con SCL bassa. Il fronte di STOP è la
               risalita di SDA mentre SCL è realmente alta. */
            HAL_GPIO_WritePin(GPIOB, BOOT_SCL, GPIO_PIN_RESET);
            if (!BootBusWait(5)) return "timer";
            if (BootBusLevels() & 1u) return "stop-fail";
            HAL_GPIO_WritePin(GPIOB, BOOT_SDA, GPIO_PIN_RESET);
            if (!BootBusWait(5)) return "timer";
            HAL_GPIO_WritePin(GPIOB, BOOT_SCL, GPIO_PIN_SET);
            if (!BootBusClockHigh()) return "scl-low";
            if (!BootBusWait(5)) return "timer";
            if (BootBusLevels() != 1u) return "stop-fail";
            HAL_GPIO_WritePin(GPIOB, BOOT_SDA, GPIO_PIN_SET);
            if (!BootBusWait(5)) return "timer";
            boot_bus_stop_ok = BootBusLevels() == 3u;
            return boot_bus_stop_ok ? "cleared" : "stop-fail";
        }
    }
    return "sda-low";
}

static void I2C1_BootClear(void)
{
    GPIO_InitTypeDef pins = {0};
    HAL_NVIC_DisableIRQ(I2C1_EV_IRQn);
    HAL_NVIC_DisableIRQ(I2C1_ER_IRQn);
    __HAL_RCC_GPIOB_CLK_ENABLE();

    /* Disconnetti AF, poi precarica ODR alto prima di abilitare open-drain. */
    pins.Pin = BOOT_PINS;
    pins.Mode = GPIO_MODE_INPUT;
    HAL_GPIO_Init(GPIOB, &pins);
    HAL_GPIO_WritePin(GPIOB, BOOT_PINS, GPIO_PIN_SET);
    pins.Mode = GPIO_MODE_OUTPUT_OD;
    HAL_GPIO_Init(GPIOB, &pins);

    boot_cycles_per_us = SystemCoreClock / 1000000u;
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
    bool timed = BootBusWait(5);
    boot_bus_entry = BootBusLevels();
    boot_bus_result = timed ? BootBusClear() : "timer";

    /* In caso di errore STOP, rilascia SDA per ultima con SCL rilasciata. */
    HAL_GPIO_WritePin(GPIOB, BOOT_SCL, GPIO_PIN_SET);
    HAL_GPIO_WritePin(GPIOB, BOOT_SDA, GPIO_PIN_SET);
    boot_bus_after = BootBusLevels();
    boot_bus_clear_ok = timed && (boot_bus_entry == 3u || boot_bus_stop_ok);
    if (boot_bus_clear_ok && boot_bus_after != 3u)
    {
        boot_bus_clear_ok = false;
        boot_bus_result = "lines-low";
    }
}

bool I2C1_BootReady(void)
{
    if (!boot_bus_clear_ok) return false;
    if (BootBusLevels() != 3u)
    {
        boot_bus_result = "lines-low";
        return false;
    }
    if (__HAL_I2C_GET_FLAG(&hi2c1, I2C_FLAG_BUSY))
    {
        /* Un solo reset periferico, con linee rilasciate e nessun client. */
        boot_bus_reset = 1;
        HAL_NVIC_DisableIRQ(I2C1_EV_IRQn);
        HAL_NVIC_DisableIRQ(I2C1_ER_IRQn);
        if (HAL_I2C_DeInit(&hi2c1) != HAL_OK)
        {
            boot_bus_result = "deinit-fail";
            return false;
        }
        __HAL_RCC_I2C1_FORCE_RESET();
        (void)RCC->APB1LRSTR;
        __HAL_RCC_I2C1_RELEASE_RESET();
        MX_I2C1_Init();
    }
    if (BootBusLevels() != 3u || __HAL_I2C_GET_FLAG(&hi2c1, I2C_FLAG_BUSY) ||
        hi2c1.State != HAL_I2C_STATE_READY || hi2c1.Lock != HAL_UNLOCKED)
    {
        boot_bus_result = "not-ready";
        return false;
    }
    return true;
}

void I2C1_FormatBootClear(char *out, size_t capacity)
{
    snprintf(out, capacity, " clear=%s in=%u out=%u clocks=%u i2crst=%u\r\n",
             boot_bus_result, boot_bus_entry, boot_bus_after, boot_bus_pulses, boot_bus_reset);
}
#endif

/* USER CODE END 0 */

I2C_HandleTypeDef hi2c1;

/* I2C1 init function */
void MX_I2C1_Init(void)
{

  /* USER CODE BEGIN I2C1_Init 0 */
#if defined(ADSW_I2C_BOOT_RECOVERY)
  if (hi2c1.Instance == NULL) I2C1_BootClear();
#endif

  /* USER CODE END I2C1_Init 0 */

  /* USER CODE BEGIN I2C1_Init 1 */

  /* USER CODE END I2C1_Init 1 */
  hi2c1.Instance = I2C1;
  hi2c1.Init.Timing = 0x307075B1;
  hi2c1.Init.OwnAddress1 = 0;
  hi2c1.Init.AddressingMode = I2C_ADDRESSINGMODE_7BIT;
  hi2c1.Init.DualAddressMode = I2C_DUALADDRESS_DISABLE;
  hi2c1.Init.OwnAddress2 = 0;
  hi2c1.Init.OwnAddress2Masks = I2C_OA2_NOMASK;
  hi2c1.Init.GeneralCallMode = I2C_GENERALCALL_DISABLE;
  hi2c1.Init.NoStretchMode = I2C_NOSTRETCH_DISABLE;
  if (HAL_I2C_Init(&hi2c1) != HAL_OK)
  {
    Error_Handler();
  }

  /** Configure Analogue filter
  */
  if (HAL_I2CEx_ConfigAnalogFilter(&hi2c1, I2C_ANALOGFILTER_ENABLE) != HAL_OK)
  {
    Error_Handler();
  }

  /** Configure Digital filter
  */
  if (HAL_I2CEx_ConfigDigitalFilter(&hi2c1, 0) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN I2C1_Init 2 */
    /* IRQ abilitati solo dopo HAL init e filtri; il recovery NFC li riabilita
       a sua volta dopo HAL_I2C_Init. Nessun reset o clock forzato del bus. */
    HAL_NVIC_ClearPendingIRQ(I2C1_EV_IRQn);
    HAL_NVIC_ClearPendingIRQ(I2C1_ER_IRQn);
    HAL_NVIC_EnableIRQ(I2C1_EV_IRQn);
    HAL_NVIC_EnableIRQ(I2C1_ER_IRQn);

  /* USER CODE END I2C1_Init 2 */

}

void HAL_I2C_MspInit(I2C_HandleTypeDef* i2cHandle)
{

  GPIO_InitTypeDef GPIO_InitStruct = {0};
  RCC_PeriphCLKInitTypeDef PeriphClkInitStruct = {0};
  if(i2cHandle->Instance==I2C1)
  {
  /* USER CODE BEGIN I2C1_MspInit 0 */
    /* Prima del setup HAL l'handle non è ancora pronto per callback/IRQ residui. */
    HAL_NVIC_DisableIRQ(I2C1_EV_IRQn);
    HAL_NVIC_DisableIRQ(I2C1_ER_IRQn);
    HAL_NVIC_ClearPendingIRQ(I2C1_EV_IRQn);
    HAL_NVIC_ClearPendingIRQ(I2C1_ER_IRQn);

  /* USER CODE END I2C1_MspInit 0 */

  /** Initializes the peripherals clock
  */
    PeriphClkInitStruct.PeriphClockSelection = RCC_PERIPHCLK_I2C1;
    PeriphClkInitStruct.I2c123ClockSelection = RCC_I2C123CLKSOURCE_D2PCLK1;
    if (HAL_RCCEx_PeriphCLKConfig(&PeriphClkInitStruct) != HAL_OK)
    {
      Error_Handler();
    }

    __HAL_RCC_GPIOB_CLK_ENABLE();
    /**I2C1 GPIO Configuration
    PB6     ------> I2C1_SCL
    PB7     ------> I2C1_SDA
    */
    GPIO_InitStruct.Pin = GPIO_PIN_6|GPIO_PIN_7;
    GPIO_InitStruct.Mode = GPIO_MODE_AF_OD;
    GPIO_InitStruct.Pull = GPIO_NOPULL;
    GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
    GPIO_InitStruct.Alternate = GPIO_AF4_I2C1;
    HAL_GPIO_Init(GPIOB, &GPIO_InitStruct);

    /* I2C1 clock enable */
    __HAL_RCC_I2C1_CLK_ENABLE();
  /* USER CODE BEGIN I2C1_MspInit 1 */
    /* Qui soltanto priorità: HAL_I2C_Init non ha ancora completato il setup. */
    HAL_NVIC_SetPriority(I2C1_EV_IRQn, 2, 0);
    HAL_NVIC_SetPriority(I2C1_ER_IRQn, 2, 0);
    HAL_NVIC_ClearPendingIRQ(I2C1_EV_IRQn);
    HAL_NVIC_ClearPendingIRQ(I2C1_ER_IRQn);


  /* USER CODE END I2C1_MspInit 1 */
  }
}

void HAL_I2C_MspDeInit(I2C_HandleTypeDef* i2cHandle)
{

  if(i2cHandle->Instance==I2C1)
  {
  /* USER CODE BEGIN I2C1_MspDeInit 0 */

  /* USER CODE END I2C1_MspDeInit 0 */
    /* Peripheral clock disable */
    __HAL_RCC_I2C1_CLK_DISABLE();

    /**I2C1 GPIO Configuration
    PB6     ------> I2C1_SCL
    PB7     ------> I2C1_SDA
    */
    HAL_GPIO_DeInit(GPIOB, GPIO_PIN_6);

    HAL_GPIO_DeInit(GPIOB, GPIO_PIN_7);

  /* USER CODE BEGIN I2C1_MspDeInit 1 */
    HAL_NVIC_DisableIRQ(I2C1_EV_IRQn);
    HAL_NVIC_DisableIRQ(I2C1_ER_IRQn);


  /* USER CODE END I2C1_MspDeInit 1 */
  }
}

/* USER CODE BEGIN 1 */

/* USER CODE END 1 */

