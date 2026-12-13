#ifndef BOOT_USB_CDC_H
#define BOOT_USB_CDC_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
bool BootUSB_Init(void);
void BootUSB_Suspend(void);
bool BootUSB_Suspended(void);
void BootUSB_Poll(void);
bool BootUSB_ReadByte(uint8_t *byte);
bool BootUSB_Send(const uint8_t *data, size_t size);
bool BootUSB_TxIdle(void);
bool BootUSB_TakeResetEvent(void);
uint32_t BootUSB_Milliseconds(void);
void BootUSB_Reboot(void) __attribute__((noreturn));
#endif
