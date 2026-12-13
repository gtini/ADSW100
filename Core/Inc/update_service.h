#ifndef ADSW_UPDATE_SERVICE_H
#define ADSW_UPDATE_SERVICE_H

#include <stdbool.h>
#include <stddef.h>

bool UpdateService_PhysicalAccess(void);
bool UpdateService_Ready(void);
/* Main: ritorna senza reset se TX, bobine o salvataggio sono occupati. */
void UpdateService_TryReset(void);
void UpdateService_TryDmxReset(void);
/* Main: risposte CDC strutturate, sole letture salvo richiesta esplicita di ingresso. */
bool UpdateService_Cdc(char *line, char *response, size_t capacity, bool *enter);

#endif
