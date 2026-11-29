"""Esegue il codice boot I2C con un modello open-drain di PB6/PB7."""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]

MOCK = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

enum { GPIO_PIN_6=64, GPIO_PIN_7=128, GPIO_PIN_SET=1, GPIO_PIN_RESET=0,
       GPIO_MODE_INPUT, GPIO_MODE_OUTPUT_OD, I2C1_EV_IRQn, I2C1_ER_IRQn,
       HAL_OK=0, HAL_I2C_STATE_READY=0x20, HAL_UNLOCKED=0, I2C_FLAG_BUSY=0x8000 };
typedef struct { unsigned Pin, Mode; } GPIO_InitTypeDef;
typedef struct { unsigned State, Lock, flags; } Handle;
static Handle hi2c1;
static struct { unsigned IDR; } gpio;
static struct { unsigned APB1LRSTR; } rcc;
static struct { unsigned DEMCR; } debug;
typedef struct { uint32_t CYCCNT, CTRL; } Counter;
static Counter counter;
static unsigned SystemCoreClock=480000000;
static unsigned held, mode, odr, edges, release_at, stretch_at, stop, reset_calls;
static bool busy_after_reset, timer_stalled;
static Counter *timer(void)
{
    if (!timer_stalled) counter.CYCCNT += 80;
    return &counter;
}
#define GPIOB (&gpio)
#define RCC (&rcc)
#define CoreDebug (&debug)
#define DWT timer()
#define DWT_CTRL_CYCCNTENA_Msk 1
#define CoreDebug_DEMCR_TRCENA_Msk 1
#define __HAL_RCC_GPIOB_CLK_ENABLE() ((void)0)
#define __HAL_RCC_I2C1_FORCE_RESET() (++reset_calls)
#define __HAL_RCC_I2C1_RELEASE_RESET() ((void)0)
#define __HAL_I2C_GET_FLAG(h, f) ((h)->flags & (f))
static void HAL_NVIC_DisableIRQ(unsigned irq) {(void)irq;}
static void levels(void) {gpio.IDR = (mode == GPIO_MODE_OUTPUT_OD ? odr : 192) & ~held;}
static void HAL_GPIO_Init(void *port, GPIO_InitTypeDef *pins)
{
    assert(port==GPIOB && pins->Pin==192);
    mode=pins->Mode;
    if (mode==GPIO_MODE_OUTPUT_OD) assert(odr==192);
    levels();
}
static void HAL_GPIO_WritePin(void *port, unsigned pins, unsigned set)
{
    assert(port==GPIOB);
    unsigned previous=gpio.IDR;
    if (set) {
        if ((pins & 64) && !(odr & 64) && mode==GPIO_MODE_OUTPUT_OD) {
            ++edges;
            if (edges==release_at) held &= ~128u;
            if (edges==stretch_at) held |= 64;
        }
        odr |= pins;
    } else {
        assert(mode==GPIO_MODE_OUTPUT_OD);
        if (pins==128) assert(!(gpio.IDR & 64));
        odr &= ~pins;
    }
    levels();
    if ((previous & 64) && !(previous & 128) && gpio.IDR==192 && pins==128) ++stop;
}
static int HAL_I2C_DeInit(Handle *h) {(void)h; return HAL_OK;}
static void MX_I2C1_Init(void) {hi2c1.flags = busy_after_reset ? I2C_FLAG_BUSY : 0;}
'''

CASES = r'''
static void setup(unsigned hold, unsigned release, unsigned stretch)
{
    held=hold; release_at=release; stretch_at=stretch;
    edges=stop=reset_calls=odr=mode=0;
    boot_bus_entry=boot_bus_after=boot_bus_pulses=boot_bus_reset=0;
    boot_bus_clear_ok=boot_bus_stop_ok=busy_after_reset=timer_stalled=false;
    hi2c1=(Handle){.State=HAL_I2C_STATE_READY};
}
int main(void)
{
    setup(0,0,0); I2C1_BootClear();
    assert(I2C1_BootReady() && !edges && !stop && !strcmp(boot_bus_result,"idle"));
    setup(192,0,0); I2C1_BootClear();
    assert(!I2C1_BootReady() && !edges && !stop && !strcmp(boot_bus_result,"scl-low"));
    for (unsigned n=1;n<=8;n++) {
        setup(128,n,0); I2C1_BootClear();
        assert(I2C1_BootReady() && boot_bus_pulses==n && stop==1 && gpio.IDR==192);
        assert(edges==n+1 && !strcmp(boot_bus_result,"cleared"));
    }
    setup(128,9,0); I2C1_BootClear();
    assert(!I2C1_BootReady() && edges==9 && !stop && !strcmp(boot_bus_result,"stop-budget"));
    setup(128,0,0); I2C1_BootClear();
    assert(!I2C1_BootReady() && edges==9 && !stop && !strcmp(boot_bus_result,"sda-low"));
    setup(128,0,2); I2C1_BootClear();
    assert(!I2C1_BootReady() && boot_bus_pulses==1 && edges==2 && !stop);
    setup(128,1,2); I2C1_BootClear();
    assert(!I2C1_BootReady() && boot_bus_pulses==1 && odr==192 && !stop);
    setup(128,0,0); timer_stalled=true; I2C1_BootClear();
    assert(!I2C1_BootReady() && !edges && !strcmp(boot_bus_result,"timer"));
    setup(0,0,0); I2C1_BootClear(); hi2c1.flags=I2C_FLAG_BUSY;
    assert(I2C1_BootReady() && boot_bus_reset && reset_calls==1 && !edges);
    setup(0,0,0); I2C1_BootClear(); hi2c1.flags=I2C_FLAG_BUSY; busy_after_reset=true;
    assert(!I2C1_BootReady() && reset_calls==1 && !strcmp(boot_bus_result,"not-ready"));
    setup(0,0,0); I2C1_BootClear(); held=64; levels(); hi2c1.flags=I2C_FLAG_BUSY;
    assert(!I2C1_BootReady() && reset_calls==0 && !strcmp(boot_bus_result,"lines-low"));
    puts("I2C BOOT CLEAR: idle, clock basso, rilascio 1..9, STOP, timeout e reset mirato PASS");
}
'''


def run():
    source = (ROOT / "Core/Src/i2c.c").read_text()
    implementation = source.split("/* USER CODE BEGIN 0 */", 1)[1].split("/* USER CODE END 0 */", 1)[0]
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        harness = folder / "test.c"
        harness.write_text(MOCK + implementation + CASES)
        executable = folder / "test"
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-DADSW_I2C_BOOT_RECOVERY", str(harness), "-o", str(executable)], check=True)
        subprocess.run([str(executable)], check=True)


if __name__ == "__main__":
    run()
