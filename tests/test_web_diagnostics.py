"""Prove host delle letture Web UI con GPIO e MDIO sostituiti da stub."""

import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
gpio = (ROOT / "Core/Src/gpio.c").read_text().split("/* USER CODE BEGIN 2 */")[1].split("/* USER CODE END 2 */")[0]
lan = (ROOT / "Core/Src/LAN9303.c").read_text().split("static LAN9303_PortDiagnostics diag_cache")[1].split("// ------------------------")[0]
main = (ROOT / "Core/Src/main.c").read_text()
heartbeat = main[main.index("static bool relay_enable_started;"):main.index("void task_1ms(void)")]
header = (ROOT / "Core/Inc/LAN9303.h").read_text().split("typedef struct")[1].split("} LAN9303_PortDiagnostics;")[0]

stubs = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
static uint32_t tick;
static uint32_t HAL_GetTick(void) { return tick; }
#define GPIO_PIN_5 (1u << 5)
#define GPIO_PIN_6 (1u << 6)
#define GPIO_PIN_7 (1u << 7)
#define GPIO_PIN_8 (1u << 8)
#define GPIO_MODE_INPUT 0u
#define GPIO_NOPULL 0u
typedef struct { uint32_t Pin, Mode, Pull; } GPIO_InitTypeDef;
static struct { uint32_t IDR; } gpio_e;
#define GPIOE (&gpio_e)
static bool gpio_configured;
static void HAL_GPIO_Init(void *port, GPIO_InitTypeDef *init)
{
    assert(port == GPIOE && init->Pin == GPIO_PIN_8);
    assert(init->Mode == GPIO_MODE_INPUT && init->Pull == GPIO_NOPULL);
    gpio_configured = true;
}

#define HAL_OK 0
#define HAL_ERROR 1
#define LAN9303_BYTE_TEST 0x64u
#define LAN9303_PHY1_ADDR 1u
#define LAN9303_PHY2_ADDR 2u
static bool bus_error;
static int phy_error;
static int invalid_direction = -1;
static uint16_t bmsr[2];
static unsigned reads[2];
static uint32_t counts[4];

static int LAN9303_SMI_Read32(uint32_t reg, uint32_t *value)
{
    assert(reg == LAN9303_BYTE_TEST);
    *value = bus_error ? UINT32_MAX : 0x87654321u;
    return HAL_OK;
}

static int LAN9303_ReadPHYRegister(uint8_t phy, uint8_t reg, uint16_t *value)
{
    assert(reg == 1 && (phy == 1 || phy == 2));
    unsigned index = phy - 1u;
    if (phy_error == phy) return HAL_ERROR;
    /* La prima lettura rappresenta un evento precedente, la seconda lo stato attuale. */
    *value = (reads[index]++ % 2u == 0) ? (bmsr[index] ^ 4u) : bmsr[index];
    return HAL_OK;
}

static int LAN9303_ReadIndirect(uint32_t reg, uint32_t *value)
{
    const uint32_t addresses[] = {0x0818, 0x0853, 0x0C18, 0x0C53};
    for (int i = 0; i < 4; ++i)
    {
        if (reg != addresses[i]) continue;
        if (i == invalid_direction) return HAL_ERROR;
        *value = counts[i];
        counts[i] = 0;
        return HAL_OK;
    }
    assert(false);
    return HAL_ERROR;
}
"""

tests = r"""
static void Sample(LAN9303_PortDiagnostics ports[2])
{
    tick += 1000;
    for (unsigned i = 0; i < 7; ++i) LAN9303_DiagnosticsService();
    LAN9303_ReadPortDiagnostics(ports);
}

int main(void)
{
    assert(!Relay_EnableCommandActive());
    relay_enable_started = true;
    relay_enable_last_toggle = UINT32_MAX - 1u;
    tick = 0;
    assert(Relay_EnableCommandActive());
    tick = 1;
    assert(!Relay_EnableCommandActive());

    GPIO_DigitalInputsInit();
    assert(gpio_configured);
    const uint32_t pins[] = {GPIO_PIN_5, GPIO_PIN_6, GPIO_PIN_8, GPIO_PIN_7};
    for (unsigned bits = 0; bits < 16; ++bits)
    {
        gpio_e.IDR = UINT32_MAX;
        for (unsigned input = 0; input < 4; ++input)
            if (bits & (1u << input)) gpio_e.IDR &= ~pins[input];
        assert(GPIO_DigitalInputsActiveMask() == bits);
    }

    LAN9303_PortDiagnostics ports[2];
    bmsr[0] = 0x782Du;
    bmsr[1] = 0x7829u;
    counts[0] = 3; counts[1] = 7; counts[2] = 5;
    Sample(ports);
    assert(ports[0].link_valid && ports[0].link_up && ports[0].activity_valid);
    assert(ports[0].activity_count == 10);
    assert(ports[1].link_valid && !ports[1].link_up && ports[1].activity_count == 0);
    bmsr[1] |= 4u;
    counts[2] = 4; counts[3] = 8;
    phy_error = 1;
    Sample(ports);
    assert(!ports[0].link_valid && !ports[0].activity_valid);
    assert(ports[1].link_up && ports[1].activity_count == 12);
    phy_error = 0;
    invalid_direction = 1;
    counts[0] = 2;
    Sample(ports);
    assert(ports[0].link_valid && !ports[0].activity_valid);
    assert(ports[1].activity_valid && ports[1].activity_count == 12);
    invalid_direction = -1;
    Sample(ports);
    assert(ports[0].activity_valid && ports[0].activity_count == 12);
    bmsr[1] = 0xffff;
    Sample(ports);
    assert(ports[0].link_valid && !ports[1].link_valid);
    bus_error = true;
    Sample(ports);
    assert(!ports[0].link_valid && !ports[1].link_valid);
    puts("WEB_DIAG: 16 combinazioni GPIO, latch-low, link indipendenti, contatori ed errori MDIO PASS");
}
"""

with tempfile.TemporaryDirectory() as directory:
    source = Path(directory) / "diagnostics.c"
    executable = Path(directory) / "diagnostics"
    source.write_text(stubs + gpio + "typedef struct" + header + "} LAN9303_PortDiagnostics;\n"
                      + "static LAN9303_PortDiagnostics diag_cache" + lan + heartbeat + tests)
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(executable)], check=True)
    subprocess.run([str(executable)], check=True)
