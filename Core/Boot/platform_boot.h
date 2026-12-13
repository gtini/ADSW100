#ifndef ADSW_BOOT_PLATFORM_H
#define ADSW_BOOT_PLATFORM_H

#include "../Update/image_validation.h"

void BootPlatform_Init(void);
bool BootPlatform_FlashCompatible(void);
void BootPlatform_Jump(const ImageValidation_Result *image) __attribute__((noreturn));
void BootPlatform_Idle(void) __attribute__((noreturn));

#endif
