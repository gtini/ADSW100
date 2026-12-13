# Build indipendente dal progetto applicativo CubeIDE.
PREFIX ?= arm-none-eabi-
CC := $(PREFIX)gcc
OBJCOPY := $(PREFIX)objcopy
OUT ?= Release/.boot
# Usa lo stesso nome di target nei .d anche se OUT è indicato come percorso assoluto nel progetto.
override OUT := $(patsubst $(CURDIR)/%,%,$(OUT))
HAL := Drivers/STM32H7xx_HAL_Driver
USBD := Middlewares/ST/STM32_USB_Device_Library
ARCH := -mcpu=cortex-m7 -mthumb -mfpu=fpv5-d16 -mfloat-abi=hard
INCLUDES := -ICore/Boot/USB -ICore/Inc -I$(HAL)/Inc -I$(USBD)/Core/Inc -I$(USBD)/Class/CDC/Inc \
            -IDrivers/CMSIS/Include -IDrivers/CMSIS/Device/ST/STM32H7xx/Include
CFLAGS := $(ARCH) $(INCLUDES) -DSTM32H743xx -DUSE_HAL_DRIVER -std=c11 -Os -g3 -Wall -Wextra \
          -ffreestanding -fno-unwind-tables -fno-asynchronous-unwind-tables -ffunction-sections -fdata-sections
BOOT := Core/Boot
UPDATE := Core/Update
PROJECT := $(addprefix $(BOOT)/,bootloader.c platform_stm32h743.c boot_dmx.c boot_usb_cdc.c boot_usb_protocol.c firmware_transfer.c) \
           $(addprefix $(UPDATE)/,crc32.c image_validation.c update_engine.c dmx_fw_protocol.c)
VENDOR := $(addprefix $(HAL)/Src/stm32h7xx_,hal_pcd.c hal_pcd_ex.c ll_usb.c) \
          $(addprefix $(USBD)/Core/Src/,usbd_core.c usbd_ctlreq.c usbd_ioreq.c) \
          $(USBD)/Class/CDC/Src/usbd_cdc.c
OBJECTS := $(addprefix $(OUT)/,$(PROJECT:.c=.o) $(VENDOR:.c=.o) $(BOOT)/boot_startup.o)

.PHONY: all
all: $(OUT)/ADSW100.boot.bin $(OUT)/ADSW100.boot.hex

$(OUT)/ADSW100.boot.elf: $(OBJECTS) $(BOOT)/boot.ld $(BOOT)/Makefile
	$(CC) $(ARCH) -nostartfiles --specs=nano.specs --specs=nosys.specs \
	    -T$(BOOT)/boot.ld -Wl,--gc-sections,-z,noexecstack,-Map,$(@:.elf=.map) $(OBJECTS) -o $@

$(OUT)/%.bin: $(OUT)/%.elf
	$(OBJCOPY) --gap-fill 0xFF -O binary $< $@

$(OUT)/%.hex: $(OUT)/%.elf
	$(OBJCOPY) -O ihex $< $@

$(OUT)/%.o: %.c $(BOOT)/Makefile
	@mkdir -p $(@D)
	$(CC) $(CFLAGS) $(if $(filter $(PROJECT),$<),-Werror) -MMD -MP -c $< -o $@

$(OUT)/%.o: %.s $(BOOT)/Makefile
	@mkdir -p $(@D)
	$(CC) $(ARCH) -g3 -c $< -o $@

-include $(OBJECTS:.o=.d)
