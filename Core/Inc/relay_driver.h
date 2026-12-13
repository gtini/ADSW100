/*
 * relay_driver.h
 *
 *  Created on: Aug 15, 2025
 *      Author: gianlucatini
 */

#ifndef RELAY_DRIVER_H
#define RELAY_DRIVER_H

#include "stm32h7xx_hal.h"
#include <stdint.h>
#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

// tipi
typedef enum {
    ST_UNKN,
    ST_OFF,
    ST_ON,
    ST_GUARD
} RLY_STATUS;

// costanti
#define N_RLY           12
#define RLY_PULSE       40
#define RLY_GUARD       30

// variabili globali
extern RLY_STATUS rlyStatus[N_RLY];
extern int32_t    rlyTimer[N_RLY];

// prototipi pubblici
void     InitRelay(void);
void     RelayTask(void);
/* ISR TIM6, servizio non bloccante delle bobine. */
void Relay_PulseService1ms(void);
/* Snapshot main: true mentre una bobina è in fase di impulso. */
bool Relay_PulseActive(void);
/* Main: sospende solo nuovi impulsi. TIM6 completa sempre quelli in corso. */
void Relay_HoldPulses(bool hold);
/* Main: comando retrigger recente; nessun feedback dal relè o dal monostabile. */
bool Relay_EnableCommandActive(void);

// API per modalità manuale / lettura stato ===
void     Relay_ManualEnter(void);         // abilita override manuale dagli stati attuali
void     Relay_ManualExit(void);          // disabilita override manuale
void     Relay_ManualToggle(uint8_t idx); // idx = 0..N_RLY-1, toggle ON/OFF
bool     Relay_ManualActive(void);
uint32_t Relay_ManualRevision(void);
typedef enum
{
    RELAY_MANUAL_OK,
    RELAY_MANUAL_INVALID,
    RELAY_MANUAL_UNAVAILABLE,
    RELAY_MANUAL_BUSY
} relay_manual_result_t;
/* Main, non bloccante. Imposta il target logico (indice 0..11). TIM6 pilota le bobine. */
relay_manual_result_t Relay_ManualSetOutput(uint8_t idx, bool on);
/* Main: vista in sola lettura valida fino al prossimo task ricezione, 0..512 byte. */
uint16_t Relay_GetSource(uint8_t proto, const uint8_t **data);
uint16_t Relay_GetOnMask(void);           // bit i = 1 se relè i è ON

#ifdef __cplusplus
}
#endif

#endif /* RELAY_DRIVER_H */
