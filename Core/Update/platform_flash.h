#ifndef PLATFORM_FLASH_H
#define PLATFORM_FLASH_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct
{
    uint32_t app_start;
    uint32_t app_limit;
    uint32_t program_unit;
} PlatformFlash_Geometry;

typedef struct
{
    uint32_t address;
    uint32_t size;
} PlatformFlash_Unit;

typedef enum
{
    PLATFORM_FLASH_OK = 0,
    PLATFORM_FLASH_BOUNDS,
    PLATFORM_FLASH_CONTEXT,
    PLATFORM_FLASH_HARDWARE,
    PLATFORM_FLASH_NOT_ERASED
} PlatformFlash_Error;

bool PlatformFlash_GetGeometry(PlatformFlash_Geometry *geometry);
bool PlatformFlash_GetEraseUnit(uint32_t address, PlatformFlash_Unit *unit);
bool PlatformFlash_EraseUnit(const PlatformFlash_Unit *unit);
bool PlatformFlash_ProgramUnit(uint32_t address, const uint8_t *data, size_t length);
bool PlatformFlash_Read(uint32_t address, uint8_t *data, size_t length);
PlatformFlash_Error PlatformFlash_GetLastError(void);
uint32_t PlatformFlash_GetHardwareFlags(void);
#endif
