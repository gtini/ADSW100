#ifndef BOOT_USBD_CONF_H
#define BOOT_USBD_CONF_H
#include <stddef.h>
#include <stdint.h>
#include "stm32h7xx_hal.h"
#define USBD_MAX_NUM_INTERFACES 2U
#define USBD_MAX_NUM_CONFIGURATION 1U
#define USBD_MAX_STR_DESC_SIZ 96U
#define USBD_DEBUG_LEVEL 0U
#define USBD_LPM_ENABLED 0U
#define USBD_SELF_POWERED 1U
#define USBD_SUPPORT_USER_STRING_DESC 0U
#define USBD_CLASS_USER_STRING_DESC 0U
#define DEVICE_FS 0U
void *BootUSB_Allocate(uint32_t size);
void BootUSB_Free(void *data);
void *BootUSB_Memset(void *data, int value, size_t size);
void *BootUSB_Memcpy(void *to, const void *from, size_t size);
#define USBD_malloc BootUSB_Allocate
#define USBD_free BootUSB_Free
#define USBD_memset BootUSB_Memset
#define USBD_memcpy BootUSB_Memcpy
#define USBD_Delay HAL_Delay
#define USBD_UsrLog(...)
#define USBD_ErrLog(...)
#define USBD_DbgLog(...)
#endif
