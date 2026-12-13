  .syntax unified
  .cpu cortex-m7
  .thumb

  .section .boot_vector,"a",%progbits
  .word __boot_stack_top
  .word Boot_Reset_Handler
  .word Boot_Fault_Handler /* NMI */
  .word Boot_HardFault_Handler
  .rept 162
  .word Boot_Fault_Handler
  .endr

  .section .text.Boot_Reset_Handler,"ax",%progbits
  .global Boot_Reset_Handler
  .type Boot_Reset_Handler, %function
  .thumb_func
Boot_Reset_Handler:
  cpsid i
  ldr sp, =__boot_stack_top
  ldr r0, =__boot_data_load
  ldr r1, =__boot_data_start
  ldr r2, =__boot_data_end
1:
  cmp r1, r2
  bcs 2f
  ldr r3, [r0], #4
  str r3, [r1], #4
  b 1b
2:
  ldr r0, =__boot_bss_start
  ldr r1, =__boot_bss_end
  movs r2, #0
3:
  cmp r0, r1
  bcs 4f
  str r2, [r0], #4
  b 3b
4:
  bl Boot_Main
  b Boot_Fault_Handler
  .size Boot_Reset_Handler, .-Boot_Reset_Handler

  .section .text.Boot_Fault_Handler,"ax",%progbits
  .thumb_func
Boot_Fault_Handler:
  b BootPlatform_Idle

  .thumb_func
Boot_HardFault_Handler:
  /* Nel boot si usa esclusivamente MSP, senza contesto FPU. */
  tst lr, #4
  bne Boot_Fault_Handler
  mrs r0, msp
  b BootPlatform_HandleHardFault

  .section .text.Boot_ReadFlashWord,"ax",%progbits
  .global Boot_ReadFlashWord
  .global Boot_FlashLoad
  .global Boot_FlashReadFailed
  .type Boot_ReadFlashWord, %function
  .thumb_func
Boot_ReadFlashWord:
Boot_FlashLoad:
  ldr r2, [r0]
  str r2, [r1]
  movs r0, #1
  bx lr
Boot_FlashReadFailed:
  movs r0, #0
  bx lr
  .size Boot_ReadFlashWord, .-Boot_ReadFlashWord

  .section .text.Boot_JumpAssembly,"ax",%progbits
  .global Boot_JumpAssembly
  .type Boot_JumpAssembly, %function
  .thumb_func
Boot_JumpAssembly:
  movs r2, #0
  msr control, r2
  msr basepri, r2
  msr faultmask, r2
  msr psp, r2
  msr msp, r0
  dsb
  isb
  cpsie i
  bx r1
  .size Boot_JumpAssembly, .-Boot_JumpAssembly

  .section .note.GNU-stack,"",%progbits
