/* ADSW100: settore 0 della bank 1; runtime esclusivamente in DTCM. */
ENTRY(Boot_Reset_Handler)

MEMORY
{
  FLASH (rx)  : ORIGIN = 0x08000000, LENGTH = 128K
  DTCM (xrw)  : ORIGIN = 0x20000000, LENGTH = 128K
}

__boot_stack_top = ORIGIN(DTCM) + LENGTH(DTCM) - 32;

SECTIONS
{
  .vectors : { KEEP(*(.boot_vector)) } >FLASH
  .text : { *(.text*) *(.rodata*) } >FLASH
  .ARM.extab : { *(.ARM.extab*) } >FLASH
  .ARM.exidx :
  {
    __exidx_start = .;
    *(.ARM.exidx*)
    __exidx_end = .;
  } >FLASH
  .data :
  {
    . = ALIGN(4);
    __boot_data_start = .;
    *(.data*)
    . = ALIGN(4);
    __boot_data_end = .;
  } >DTCM AT>FLASH
  __boot_data_load = LOADADDR(.data);
  .bss (NOLOAD) :
  {
    . = ALIGN(4);
    __boot_bss_start = .;
    *(.bss*) *(COMMON)
    . = ALIGN(4);
    __boot_bss_end = .;
  } >DTCM
  ASSERT(__boot_bss_end <= __boot_stack_top - 0x1000, "Stack boot DTCM insufficiente")
  ASSERT(ADDR(.vectors) == 0x08000000, "Vettori boot fuori base Flash")
}
