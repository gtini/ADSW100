#include "boot_usb_cdc.h"
#include "target_config.h"
#include "usbd_core.h"
#include "usbd_cdc.h"
#include "usbd_ctlreq.h"

#define RX_RING_SIZE 2048u
static USBD_HandleTypeDef device;
static PCD_HandleTypeDef pcd;
static USBD_CDC_HandleTypeDef class_memory;
static bool allocated;
static uint8_t receive_packet[64] __attribute__((aligned(4)));
static uint8_t transmit_packet[128] __attribute__((aligned(4)));
static uint8_t ring[RX_RING_SIZE];
static uint32_t head, tail, held_size;
static bool reset_event, suspended;
static uint32_t previous_cycles, tick_ms, fractional_cycles;

void *BootUSB_Memset(void *data, int value, size_t size)
{
    uint8_t *bytes = data;
    for (size_t i = 0u; i < size; i++)
    {
        bytes[i] = (uint8_t)value;
    }
    return data;
}

void *BootUSB_Memcpy(void *to, const void *from, size_t size)
{
    uint8_t *destination = to;
    const uint8_t *source = from;
    for (size_t i = 0u; i < size; i++)
    {
        destination[i] = source[i];
    }
    return to;
}

void *BootUSB_Allocate(uint32_t size)
{
    if (allocated || size > sizeof(class_memory))
    {
        return NULL;
    }
    allocated = true;
    return &class_memory;
}

void BootUSB_Free(void *data)
{
    if (data == &class_memory)
    {
        allocated = false;
    }
}

uint32_t BootUSB_Milliseconds(void)
{
    /* Il boot mantiene HSI a 64 MHz: accumula anche il wrap di CYCCNT, senza SysTick. */
    uint32_t cycles = DWT->CYCCNT;
    uint32_t delta = cycles - previous_cycles;
    previous_cycles = cycles;
    tick_ms += delta / 64000u;
    fractional_cycles += delta % 64000u;
    if (fractional_cycles >= 64000u)
    {
        fractional_cycles -= 64000u;
        tick_ms++;
    }
    return tick_ms;
}

uint32_t HAL_RCC_GetHCLKFreq(void)
{
    return 64000000u;
}

uint32_t HAL_GetTick(void)
{
    return BootUSB_Milliseconds();
}

void HAL_Delay(uint32_t duration)
{
    uint32_t start = BootUSB_Milliseconds();
    while (BootUSB_Milliseconds() - start < duration)
    {
        IWDG1->KR = 0xAAAAu;
    }
}

void HAL_PCD_MspInit(PCD_HandleTypeDef *handle)
{
    (void)handle;
    RCC->AHB4ENR |= RCC_AHB4ENR_GPIOAEN;
    (void)RCC->AHB4ENR;
    GPIOA->MODER = (GPIOA->MODER & ~((3u << 22) | (3u << 24))) | (2u << 22) | (2u << 24);
    GPIOA->OTYPER &= ~((1u << 11) | (1u << 12));
    GPIOA->OSPEEDR &= ~((3u << 22) | (3u << 24));
    GPIOA->PUPDR &= ~((3u << 22) | (3u << 24));
    GPIOA->AFR[1] = (GPIOA->AFR[1] & ~((15u << 12) | (15u << 16))) | (10u << 12) | (10u << 16);
    RCC->AHB1ENR |= RCC_AHB1ENR_USB2OTGFSEN;
    (void)RCC->AHB1ENR;
    /* HAL gestisce GINTMSK, ma NVIC e PRIMASK restano disabilitati: IRQHandler a polling. */
    NVIC_DisableIRQ(OTG_FS_IRQn);
}

void HAL_PCD_MspDeInit(PCD_HandleTypeDef *handle)
{
    (void)handle;
    RCC->AHB1ENR &= ~RCC_AHB1ENR_USB2OTGFSEN;
}

void HAL_PCD_SetupStageCallback(PCD_HandleTypeDef *handle)
{
    USBD_LL_SetupStage(&device, (uint8_t *)handle->Setup);
}

void HAL_PCD_DataOutStageCallback(PCD_HandleTypeDef *handle, uint8_t endpoint)
{
    USBD_LL_DataOutStage(&device, endpoint, handle->OUT_ep[endpoint].xfer_buff);
}

void HAL_PCD_DataInStageCallback(PCD_HandleTypeDef *handle, uint8_t endpoint)
{
    USBD_LL_DataInStage(&device, endpoint, handle->IN_ep[endpoint].xfer_buff);
}

void HAL_PCD_ResetCallback(PCD_HandleTypeDef *handle)
{
    (void)handle;
    reset_event = true;
    head = tail = held_size = 0u;
    USBD_LL_SetSpeed(&device, USBD_SPEED_FULL);
    USBD_LL_Reset(&device);
}

void HAL_PCD_SuspendCallback(PCD_HandleTypeDef *handle)
{
    (void)handle;
    USBD_LL_Suspend(&device);
}

void HAL_PCD_ResumeCallback(PCD_HandleTypeDef *handle)
{
    (void)handle;
    USBD_LL_Resume(&device);
}

void HAL_PCD_ConnectCallback(PCD_HandleTypeDef *handle)
{
    (void)handle;
    USBD_LL_DevConnected(&device);
}

void HAL_PCD_DisconnectCallback(PCD_HandleTypeDef *handle)
{
    (void)handle;
    reset_event = true;
    USBD_LL_DevDisconnected(&device);
}

USBD_StatusTypeDef USBD_LL_Init(USBD_HandleTypeDef *handle)
{
    pcd.Instance = USB_OTG_FS;
    pcd.pData = handle;
    handle->pData = &pcd;
    pcd.Init.dev_endpoints = 4u;
    pcd.Init.speed = PCD_SPEED_FULL;
    pcd.Init.phy_itface = PCD_PHY_EMBEDDED;
    pcd.Init.dma_enable = DISABLE;
    pcd.Init.Sof_enable = DISABLE;
    pcd.Init.low_power_enable = DISABLE;
    pcd.Init.lpm_enable = DISABLE;
    pcd.Init.battery_charging_enable = DISABLE;
    pcd.Init.vbus_sensing_enable = DISABLE;
    pcd.Init.use_dedicated_ep1 = DISABLE;
    if (HAL_PCD_Init(&pcd) != HAL_OK ||
        HAL_PCDEx_SetRxFiFo(&pcd, 0x80u) != HAL_OK ||
        HAL_PCDEx_SetTxFiFo(&pcd, 0u, 0x40u) != HAL_OK ||
        HAL_PCDEx_SetTxFiFo(&pcd, 1u, 0x60u) != HAL_OK ||
        HAL_PCDEx_SetTxFiFo(&pcd, 2u, 0x20u) != HAL_OK)
    {
        return USBD_FAIL;
    }
    return USBD_OK;
}

static USBD_StatusTypeDef Result(HAL_StatusTypeDef result)
{
    return result == HAL_OK ? USBD_OK : USBD_FAIL;
}

USBD_StatusTypeDef USBD_LL_DeInit(USBD_HandleTypeDef *handle)
{
    (void)handle;
    return Result(HAL_PCD_DeInit(&pcd));
}

USBD_StatusTypeDef USBD_LL_Start(USBD_HandleTypeDef *handle)
{
    (void)handle;
    return Result(HAL_PCD_Start(&pcd));
}

USBD_StatusTypeDef USBD_LL_Stop(USBD_HandleTypeDef *handle)
{
    (void)handle;
    return Result(HAL_PCD_Stop(&pcd));
}

USBD_StatusTypeDef USBD_LL_OpenEP(USBD_HandleTypeDef *handle, uint8_t address, uint8_t type, uint16_t size)
{
    (void)handle;
    return Result(HAL_PCD_EP_Open(&pcd, address, size, type));
}

USBD_StatusTypeDef USBD_LL_CloseEP(USBD_HandleTypeDef *handle, uint8_t address)
{
    (void)handle;
    return Result(HAL_PCD_EP_Close(&pcd, address));
}

USBD_StatusTypeDef USBD_LL_FlushEP(USBD_HandleTypeDef *handle, uint8_t address)
{
    (void)handle;
    return Result(HAL_PCD_EP_Flush(&pcd, address));
}

USBD_StatusTypeDef USBD_LL_StallEP(USBD_HandleTypeDef *handle, uint8_t address)
{
    (void)handle;
    return Result(HAL_PCD_EP_SetStall(&pcd, address));
}

USBD_StatusTypeDef USBD_LL_ClearStallEP(USBD_HandleTypeDef *handle, uint8_t address)
{
    (void)handle;
    return Result(HAL_PCD_EP_ClrStall(&pcd, address));
}

USBD_StatusTypeDef USBD_LL_SetUSBAddress(USBD_HandleTypeDef *handle, uint8_t address)
{
    (void)handle;
    return Result(HAL_PCD_SetAddress(&pcd, address));
}

USBD_StatusTypeDef USBD_LL_Transmit(USBD_HandleTypeDef *handle, uint8_t address, uint8_t *data, uint32_t size)
{
    (void)handle;
    return Result(HAL_PCD_EP_Transmit(&pcd, address, data, size));
}

USBD_StatusTypeDef USBD_LL_PrepareReceive(USBD_HandleTypeDef *handle, uint8_t address, uint8_t *data, uint32_t size)
{
    (void)handle;
    return Result(HAL_PCD_EP_Receive(&pcd, address, data, size));
}

uint8_t USBD_LL_IsStallEP(USBD_HandleTypeDef *handle, uint8_t address)
{
    (void)handle;
    return (address & 0x80u) ? pcd.IN_ep[address & 0x7Fu].is_stall : pcd.OUT_ep[address].is_stall;
}

uint32_t USBD_LL_GetRxDataSize(USBD_HandleTypeDef *handle, uint8_t address)
{
    (void)handle;
    return HAL_PCD_EP_GetRxCount(&pcd, address);
}

void USBD_LL_Delay(uint32_t duration)
{
    HAL_Delay(duration);
}

static uint8_t device_descriptor[18] =
{
    18u, USB_DESC_TYPE_DEVICE, 0u, 2u, 2u, 2u, 0u, 64u,
    0x83u, 0x04u, 0x40u, 0x57u, 0u, 3u, 1u, 2u, 3u, 1u
};
static uint8_t language_descriptor[4] =
{
    4u, USB_DESC_TYPE_STRING, 0x09u, 0x04u
};
static uint8_t string_descriptor[96];
static uint8_t serial_descriptor[52];

static uint8_t *DeviceDescriptor(USBD_SpeedTypeDef speed, uint16_t *size)
{
    (void)speed;
    *size = sizeof(device_descriptor);
    return device_descriptor;
}

static uint8_t *LanguageDescriptor(USBD_SpeedTypeDef speed, uint16_t *size)
{
    (void)speed;
    *size = sizeof(language_descriptor);
    return language_descriptor;
}

static uint8_t *String(const char *text, uint16_t *size)
{
    USBD_GetString((uint8_t *)text, string_descriptor, size);
    return string_descriptor;
}

static uint8_t *Manufacturer(USBD_SpeedTypeDef speed, uint16_t *size)
{
    (void)speed;
    return String("Studio Due", size);
}

static uint8_t *Product(USBD_SpeedTypeDef speed, uint16_t *size)
{
    (void)speed;
    return String("ADSW100 Bootloader", size);
}

static uint8_t *Serial(USBD_SpeedTypeDef speed, uint16_t *size)
{
    (void)speed;
    *size = sizeof(serial_descriptor);
    return serial_descriptor;
}

static uint8_t *Configuration(USBD_SpeedTypeDef speed, uint16_t *size)
{
    (void)speed;
    return String("Boot CDC", size);
}

static uint8_t *Interface(USBD_SpeedTypeDef speed, uint16_t *size)
{
    (void)speed;
    return String("Update", size);
}

static USBD_DescriptorsTypeDef descriptors =
{
    DeviceDescriptor, LanguageDescriptor, Manufacturer, Product, Serial, Configuration, Interface
};

static int8_t CDC_Init(void)
{
    USBD_CDC_SetTxBuffer(&device, transmit_packet, 0u);
    USBD_CDC_SetRxBuffer(&device, receive_packet);
    return USBD_OK;
}

static int8_t CDC_DeInit(void)
{
    return USBD_OK;
}

static int8_t CDC_Control(uint8_t command, uint8_t *data, uint16_t size)
{
    if (command == CDC_GET_LINE_CODING && size == 7u)
    {
        /* CDC virtuale: 115200 8N1, senza UART fisica e senza vincolare il baud PC. */
        static const uint8_t coding[7] =
        {
            0x00u, 0xC2u, 0x01u, 0x00u, 0x00u, 0x00u, 0x08u
        };
        BootUSB_Memcpy(data, coding, sizeof(coding));
    }
    return USBD_OK;
}

static uint32_t RingFree(void)
{
    return RX_RING_SIZE - 1u - ((head + RX_RING_SIZE - tail) % RX_RING_SIZE);
}

static void EnqueuePacket(uint32_t size)
{
    for (uint32_t i = 0u; i < size; i++)
    {
        ring[head] = receive_packet[i];
        head = (head + 1u) % RX_RING_SIZE;
    }
    USBD_CDC_SetRxBuffer(&device, receive_packet);
    USBD_CDC_ReceivePacket(&device);
}

static int8_t CDC_Receive(uint8_t *data, uint32_t *size)
{
    (void)data;
    if (*size > sizeof(receive_packet))
    {
        reset_event = true;
        return USBD_FAIL;
    }
    if (RingFree() < *size)
    {
        /* Nessuna perdita: non riarmare OUT; il controller risponde NAK fino al drain. */
        held_size = *size;
    }
    else
    {
        EnqueuePacket(*size);
    }
    return USBD_OK;
}

static int8_t CDC_TransmitComplete(uint8_t *data, uint32_t *size, uint8_t endpoint)
{
    (void)data;
    (void)size;
    (void)endpoint;
    return USBD_OK;
}

static USBD_CDC_ItfTypeDef interface =
{
    CDC_Init, CDC_DeInit, CDC_Control, CDC_Receive, CDC_TransmitComplete
};

bool BootUSB_Init(void)
{
    suspended = false;
    /* Nessuna modifica al clock application: questo percorso viene usato solo in update mode. */
    RCC->CR |= RCC_CR_HSI48ON;
    uint32_t start = BootUSB_Milliseconds();
    while ((RCC->CR & RCC_CR_HSI48RDY) == 0u)
    {
        if (BootUSB_Milliseconds() - start > 100u)
        {
            return false;
        }
        IWDG1->KR = 0xAAAAu;
    }
    RCC->D2CCIP2R = (RCC->D2CCIP2R & ~RCC_D2CCIP2R_USBSEL) | RCC_D2CCIP2R_USBSEL;
    PWR->CR3 |= PWR_CR3_USB33DEN;
    serial_descriptor[0] = sizeof(serial_descriptor);
    serial_descriptor[1] = USB_DESC_TYPE_STRING;
    serial_descriptor[2] = 'B';
    const uint32_t *uid = (const uint32_t *)(uintptr_t)UID_BASE;
    for (unsigned i = 0u; i < 24u; i++)
    {
        uint32_t nibble = (uid[i / 8u] >> ((7u - i % 8u) * 4u)) & 15u;
        serial_descriptor[4u + i * 2u] = (uint8_t)(nibble < 10u ? '0' + nibble : 'A' + nibble - 10u);
    }
    return USBD_Init(&device, &descriptors, DEVICE_FS) == USBD_OK &&
           USBD_RegisterClass(&device, &USBD_CDC) == USBD_OK &&
           USBD_CDC_RegisterInterface(&device, &interface) == USBD_OK && USBD_Start(&device) == USBD_OK;
}

void BootUSB_Suspend(void)
{
    if (device.pData != NULL)
    {
        (void)USBD_Stop(&device);
        (void)USBD_DeInit(&device);
        device.pData = NULL;
    }
    head = tail = held_size = 0u;
    reset_event = false;
    suspended = true;
}

bool BootUSB_Suspended(void)
{
    return suspended;
}

void BootUSB_Poll(void)
{
    HAL_PCD_IRQHandler(&pcd);
    if (held_size != 0u && RingFree() >= held_size && device.dev_state == USBD_STATE_CONFIGURED)
    {
        uint32_t size = held_size;
        held_size = 0u;
        EnqueuePacket(size);
    }
    IWDG1->KR = 0xAAAAu;
}

bool BootUSB_ReadByte(uint8_t *byte)
{
    if (tail == head)
    {
        return false;
    }
    *byte = ring[tail];
    tail = (tail + 1u) % RX_RING_SIZE;
    return true;
}

bool BootUSB_TxIdle(void)
{
    USBD_CDC_HandleTypeDef *cdc = device.pClassData;
    return device.dev_state == USBD_STATE_CONFIGURED && cdc != NULL && cdc->TxState == 0u;
}

bool BootUSB_Send(const uint8_t *data, size_t size)
{
    if (size > sizeof(transmit_packet) || !BootUSB_TxIdle())
    {
        return false;
    }
    BootUSB_Memcpy(transmit_packet, data, size);
    USBD_CDC_SetTxBuffer(&device, transmit_packet, (uint16_t)size);
    return USBD_CDC_TransmitPacket(&device) == USBD_OK;
}

bool BootUSB_TakeResetEvent(void)
{
    bool result = reset_event;
    reset_event = false;
    return result;
}

void BootUSB_Reboot(void)
{
    BootUSB_Suspend();
    HAL_Delay(100u);
    NVIC_SystemReset();
    for (;;)
    {
        __NOP();
    }
}
