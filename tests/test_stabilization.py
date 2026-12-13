#!/usr/bin/env python3
"""Test host mirati sulle implementazioni reali, con HAL/lwIP simulati.
Eseguire: python3 tests/test_stabilization.py (richiede un compilatore C host).
I mock non qualificano timing, DMA, interrupt o hardware Ethernet/USB.
"""
from pathlib import Path
import os
import re
import concurrent.futures
import sys
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
COMMON = r'''
#ifndef TEST_H_FILES
#define TEST_H_FILES
#define INC_H_FILES_H_
#define __MAIN_H
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
typedef uint16_t u16_t;
typedef uint8_t u8_t;
typedef int err_t;
typedef struct { uint32_t addr; } ip_addr_t;
typedef ip_addr_t ip4_addr_t;
struct netif { uint8_t hwaddr_len, hwaddr[6]; ip_addr_t ip,mask; };
struct udp_pcb { int dummy; };
struct pbuf { uint16_t len, tot_len; void *payload; };
static struct netif interface;
static struct netif *netif_default = &interface;
static uint32_t tick;
static bool mock_time_progress;
static uint32_t HAL_GetTick(void) { return mock_time_progress ? tick++ : tick; }
#define USB_Printf(...) ((void)0)
#define LWIP_IPV4 1
#define IPADDR_TYPE_ANY 0
#define IP_ANY_TYPE NULL
#define ERR_OK 0
#define PBUF_TRANSPORT 0
#define PBUF_RAM 0
#define IGMP_ADD_MAC_FILTER 1
#define ip_addr_cmp(a,b) ((a)->addr == (b)->addr)
#define netif_ip4_addr(n) (&(n)->ip)
#define ip4_addr1(a) ((a)->addr & 255)
#define ip4_addr2(a) (((a)->addr >> 8) & 255)
#define ip4_addr3(a) (((a)->addr >> 16) & 255)
#define ip4_addr4(a) (((a)->addr >> 24) & 255)
#define IP4_ADDR(a,b,c,d,e) ((a)->addr = (uint32_t)(uint8_t)(b) | (uint32_t)(uint8_t)(c)<<8 | (uint32_t)(uint8_t)(d)<<16 | (uint32_t)(uint8_t)(e)<<24)
#define lwip_ntohl(a) __builtin_bswap32(a)
#define lwip_htonl(a) __builtin_bswap32(a)
#define dhcp_supplied_address(n) (0)
#define netif_ip4_netmask(n) (&(n)->mask)
static char *ip4addr_ntoa_r(const ip4_addr_t *a, char *s, int n) { snprintf(s,n,"%u.%u.%u.%u",ip4_addr1(a),ip4_addr2(a),ip4_addr3(a),ip4_addr4(a)); return s; }
static char *ipaddr_ntoa(const ip_addr_t *a) { (void)a; return "mock"; }
static struct udp_pcb pcb;
static struct udp_pcb *udp_new_ip_type(int t) { (void)t; return &pcb; }
static int udp_bind(struct udp_pcb *p, void *ip, int port) { (void)p; (void)ip; (void)port; return 0; }
#define udp_recv(...) ((void)0)
#define udp_remove(...) ((void)0)
static uint8_t reply[700];
static int reply_len;
static int udp_sendto(struct udp_pcb *p, struct pbuf *b, const ip_addr_t *ip, uint16_t port) { (void)p;(void)ip;(void)port; memcpy(reply,b->payload,b->tot_len); reply_len=b->tot_len; return 0; }
static struct pbuf *pbuf_alloc(int a, unsigned n, int b) { (void)a;(void)b; struct pbuf *p=malloc(sizeof *p); p->payload=malloc(n);p->tot_len=p->len=n;return p; }
static void pbuf_free(struct pbuf *p) { free(p->payload);free(p); }
static unsigned pbuf_copy_partial(struct pbuf *p, void *out, unsigned n, unsigned off) { memcpy(out,(uint8_t *)p->payload+off,n);return n; }
static int igmp_joingroup_netif(struct netif *n,const ip4_addr_t *g) { (void)n;(void)g;return 0; }
static int igmp_leavegroup_netif(struct netif *n,const ip4_addr_t *g) { (void)n;(void)g;return 0; }
typedef struct { unsigned dummy; } GPIO_TypeDef;
typedef struct { uint32_t ISR,RDR,CR1,CR3,TDR,RQR; } UART_Registers;
typedef struct { UART_Registers *Instance; unsigned RxState,ReceptionType,ErrorCode;void *RxISR; } UART_HandleTypeDef;
#define USART_ISR_FE 1u
#define USART_ISR_NE 2u
#define USART_ISR_ORE 4u
#define USART_ISR_RXNE_RXFNE 8u
#define UART_CLEAR_FEF 1u
#define UART_CLEAR_NEF 2u
#define UART_CLEAR_OREF 4u
#define USART_CR3_EIE 1u
#define USART_CR1_RXNEIE_RXFNEIE 1u
#define HAL_UART_STATE_READY 0
#define HAL_UART_STATE_BUSY_RX 1
#define HAL_UART_RECEPTION_STANDARD 0
#define HAL_UART_ERROR_NONE 0
#define UART_MASK_COMPUTATION(h) ((void)(h))
#define READ_REG(x) (x)
#define ATOMIC_SET_BIT(x,b) ((x)|=(b))
#define __HAL_UART_CLEAR_FLAG(h,f) ((h)->Instance->ISR &= ~(f))
typedef enum {HAL_OK,HAL_ERROR,HAL_BUSY,HAL_TIMEOUT} HAL_StatusTypeDef;
typedef struct {unsigned dummy;} I2C_HandleTypeDef;
I2C_HandleTypeDef hi2c1;
static uint8_t memory[256];
static bool fail_read,fail_write;
static unsigned writes;
static unsigned corrupt_readback_after;
static HAL_StatusTypeDef injected_read_status;
static unsigned injected_read_address;
static int fail_at = -1;
static unsigned io_count;
static bool io_fail(void) { return fail_at >= 0 && io_count++ == (unsigned)fail_at; }
#define I2C_MEMADD_SIZE_8BIT 1
static void HAL_Delay(unsigned n) {(void)n;}
static HAL_StatusTypeDef HAL_I2C_IsDeviceReady(I2C_HandleTypeDef *h,unsigned a,unsigned t,unsigned ms) {(void)h;(void)a;(void)t;(void)ms;return io_fail()?HAL_ERROR:HAL_OK;}
static HAL_StatusTypeDef HAL_I2C_Mem_Read(I2C_HandleTypeDef *h,unsigned a,unsigned m,unsigned sz,uint8_t *b,unsigned n,unsigned ms) {(void)h;(void)a;(void)sz;(void)ms;if(fail_read || io_fail())return HAL_ERROR;if(injected_read_status!=HAL_OK && m==injected_read_address)return injected_read_status;memcpy(b,memory+m,n);if(corrupt_readback_after && writes>=corrupt_readback_after && m==0 && n==40) b[0]^=1;return HAL_OK;}
static HAL_StatusTypeDef HAL_I2C_Mem_Write(I2C_HandleTypeDef *h,unsigned a,unsigned m,unsigned sz,uint8_t *b,unsigned n,unsigned ms) {(void)h;(void)a;(void)sz;(void)ms;if(fail_write || io_fail())return HAL_ERROR;assert(m+n<=128);memcpy(memory+m,b,n);writes++;return HAL_OK;}
static uint32_t hardware_uid[3]={1,2,3};
#define UID_BASE ((uintptr_t)hardware_uid)
typedef enum {GPIO_PIN_RESET,GPIO_PIN_SET} GPIO_PinState;
static GPIO_TypeDef gpio;
static uint16_t coils;
static void HAL_GPIO_WritePin(GPIO_TypeDef *p,uint16_t pin,GPIO_PinState state) { (void)p; if(state)coils|=pin;else coils&=(uint16_t)~pin; }
static void HAL_GPIO_TogglePin(GPIO_TypeDef *p,uint16_t pin) { (void)p; coils^=pin; }
static uint32_t __get_PRIMASK(void) {return 0;}
#define __disable_irq() ((void)0)
#define __set_PRIMASK(k) ((void)(k))
#define DMX_LED_GPIO_Port (&gpio)
#define DMX_LED_Pin 0
#define ETH_LED_GPIO_Port (&gpio)
#define ETH_LED_Pin 0
#include "eeprom.h"
#include "defs.h"
#include "artnet.h"
#include "sacn.h"
#include "relay_driver.h"
#include "dmx_512.h"
uint16_t dmx_address=1;
uint8_t dmx_mode,active_proto,off_timeout_s,proto_priority;
uint8_t use_dhcp,lcd_backlight;
uint32_t ip_address,net_mask,gateway,dns1,dns2;
uint16_t dmx_timeout;
#ifndef ART_TEST
uint16_t artnet_universe;
#endif
#ifndef SAC_TEST
uint16_t sacn_universe=1;
uint8_t sacn_transport,sacn_min_prio;
#endif
#include "cfg_io.h"
#include "rdm.h"
static void NET_ScheduleApply(void) {}
static void LCD_Backlight_Wake(void) {}
#if !defined(EE_TEST) && !defined(BRAND_EE_TEST) && !defined(UI_TEST) && !defined(CDC_TEST) && !defined(NODE_RDM_TEST)
uint8_t dmx_port_mode;
#endif
/* Registri/tempo simulati per il proprietario USART/TIM7. */
static uint32_t SystemCoreClock=480000000;
static struct {uint32_t CTRL,CYCCNT;} dwt_registers;
#define DWT (&dwt_registers)
static struct {uint32_t DEMCR;} debug_registers;
#define CoreDebug (&debug_registers)
#define CoreDebug_DEMCR_TRCENA_Msk 1u
#define DWT_CTRL_CYCCNTENA_Msk 1u
static struct {uint32_t CR1,ARR,CNT,EGR,SR,DIER,PSC;} tim7_registers;
#define TIM7 (&tim7_registers)
#define TIM7_IRQn 55
#define USART1_IRQn 37
static uint32_t NVIC_GetEnableIRQ(int irq) {(void)irq;return 1u;}
static uint32_t NVIC_GetPendingIRQ(int irq) {(void)irq;return 0u;}
#define TIM_EGR_UG 1u
#define TIM_DIER_UIE 1u
#define TIM_CR1_URS 4u
#define TIM_SR_UIF 1u
#define __DSB() ((void)0)
#define TIM_CR1_OPM 8u
#define TIM_CR1_CEN 1u
#define USART_ISR_BUSY 128u
#define USART_CR1_RE 16u
#define USART_ISR_TXE_TXFNF 32u
#define USART_ISR_TC 16u
#define USART_CR1_TXEIE_TXFNFIE 32u
#define USART_CR1_TCIE 64u
#define UART_CLEAR_TCF 16u
#define USART_RQR_RXFRQ 1u
#define GPIO_MODE_OUTPUT_PP 1u
#define GPIO_MODE_AF_PP 2u
#define GPIO_SPEED_FREQ_HIGH 3u
#define GPIO_AF4_USART1 4u
#define SET_BIT(r,b) ((r)|=(b))
#define CLEAR_BIT(r,b) ((r)&=~(b))
#define RDM_DIR_GPIO_Port (&gpio)
#define RDM_DIR_Pin 32768u
#define RDM_TXD_GPIO_Port (&gpio)
#define RDM_TXD_Pin 16384u
#define RDM_RXD_GPIO_Port (&gpio)
#define RDM_RXD_Pin 8192u
#define LCD_BL_GPIO_Port (&gpio)
#define LCD_BL_Pin 4096u
typedef struct {uint32_t Pin,Mode,Speed,Alternate;} GPIO_InitTypeDef;
static bool line_high=true;
static GPIO_PinState HAL_GPIO_ReadPin(GPIO_TypeDef *p,uint16_t pin) {(void)p;if(pin==RDM_DIR_Pin)return coils&pin?GPIO_PIN_SET:GPIO_PIN_RESET;return line_high?GPIO_PIN_SET:GPIO_PIN_RESET;}
static void HAL_GPIO_Init(GPIO_TypeDef *p,GPIO_InitTypeDef *pin) {(void)p;(void)pin;}
#define __HAL_RCC_TIM7_CLK_ENABLE() ((void)0)
static uint32_t HAL_RCC_GetPCLK1Freq(void) {return 120000000;}
static void HAL_NVIC_SetPriority(int irq,int a,int b) {(void)irq;(void)a;(void)b;}
static unsigned timer_pending_clears;
static void HAL_NVIC_ClearPendingIRQ(int irq) {(void)irq;++timer_pending_clears;}
static void HAL_NVIC_EnableIRQ(int irq) {(void)irq;}
#ifdef DMX_TEST
static void RdmTestReceive(const uint8_t *q,uint16_t n,uint32_t end) {(void)q;(void)n;(void)end;}
#define RDM_PacketValid(q,n) (false)
#define RDM_Receive RdmTestReceive
uint16_t ArtNet_GetSlotsView(uint16_t u,const uint8_t **p) {(void)u;*p=NULL;return 0;}
uint16_t sACN_GetSlotsView(uint16_t u,const uint8_t **p) {(void)u;*p=NULL;return 0;}
#endif
#endif
'''
ART = r'''
int main(void) {
 const uint8_t *out; uint8_t a[512]={200,1},b[512]={1,220}; ip_addr_t ip={1},ip2={2},ip3={3};
 tick=100; ArtNet_OnDataPacket(0,1,a,2,&ip,6454); assert(ArtNet_GetSlotsView(0,&out)==2 && out[0]==200);
 ArtNet_OnDataPacket(0,1,b,2,&ip,6454); assert(ArtNet_GetSlotsView(0,&out)==2 && out[0]==200);
 ArtNet_OnDataPacket(0,2,b,2,&ip2,6454); assert(ArtNet_GetSlotsView(0,&out)==2 && out[0]==200 && out[1]==220);
 ArtNet_OnDataPacket(0,2,b,2,&ip3,6454); assert(sources[0].ip.addr!=3 && sources[1].ip.addr!=3);
 for(unsigned u=1;u<200;u++) ArtNet_OnDataPacket(u,1,a,2,&ip,6454);
 assert(ArtNet_FindUniverse(0,false));
 tick+=3000; assert(ArtNet_GetSlotsView(0,&out)==0 && out==NULL);
 artnet_universe=0x1234; assert(ArtNet_GetSlotsView(0x1234,&out)==0);
 send_artpoll_reply(&ip,6454); assert(reply_len==239 && reply[14]==0x36 && reply[15]==0x19 && reply[18]==0x12 && reply[19]==3 && reply[190]==4);
 uint8_t pkt[530]={0};memcpy(pkt,"Art-Net",8);pkt[9]=0x50;pkt[11]=14;pkt[14]=0x34;pkt[15]=0x12;pkt[16]=2;pkt[17]=1;
 struct pbuf *p=pbuf_alloc(0,530,0);memcpy(p->payload,pkt,530);artnet_udp_recv(NULL,&pcb,p,&ip,6454);assert(!ArtNet_FindUniverse(0x1234,false));
 pkt[17]=0;p=pbuf_alloc(0,530,0);memcpy(p->payload,pkt,530);artnet_udp_recv(NULL,&pcb,p,&ip,6454);assert(ArtNet_GetSlotsView(0x1234,&out)==512);
 const char *manufacturer_names[]={"AXN-Systems","Videlio HMS","Generic"};
 for (unsigned id=0;id<BRAND_COUNT;id++) {
  brand=id;send_artpoll_reply(&ip,6454);assert(reply[24]==0xFA && reply[25]==0x17);
  assert(reply[20]==0xFF && reply[21]==0xFF);
  assert(strcmp((char *)reply+26,Brand_Current()->model)==0);
  assert(strcmp(Brand_Current()->manufacturer,manufacturer_names[id])==0);
  assert(strstr((char *)reply+44,manufacturer_names[id]));
 }
 assert(Brand_GetInfo(3)==NULL && Brand_GetInfo(255)==NULL);
 ArtNet_StopListening();assert(ArtNet_GetSlotsView(0x1234,&out)==0);
 return 0;
}
'''
SAC = r'''
struct netif gnetif;
static void send_packet(uint8_t seq,uint8_t prio,uint8_t cid,uint8_t value,uint8_t options) {
 uint8_t b[128]={0}; b[1]=16;memcpy(b+4,"ASC-E1.17",9);b[16]=0x70;b[17]=112;b[21]=4;b[37]=cid;
 b[38]=0x70;b[39]=90;b[43]=2;b[108]=prio;b[111]=seq;b[112]=options;b[114]=1;
 b[115]=0x70;b[116]=13;b[117]=2;b[118]=0xA1;b[122]=1;b[124]=3;b[126]=value;
 struct pbuf *p=pbuf_alloc(0,sizeof b,0);memcpy(p->payload,b,sizeof b);ip_addr_t ip={cid};sacn_rx_cb(NULL,&pcb,p,&ip,5568);
}
int main(void) {
 sacn_universe=1;const uint8_t *out;tick=10;
 send_packet(1,100,1,50,0);assert(sACN_GetSlotsView(1,&out)==2 && out[0]==50);
 send_packet(1,100,1,200,0);assert(sACN_GetSlotsView(1,&out)==2 && out[0]==50);
 send_packet(2,90,2,250,0);assert(sACN_GetSlotsView(1,&out)==2 && out[0]==50);
 send_packet(2,100,3,180,0);assert(sACN_GetSlotsView(1,&out)==2 && out[0]==180);
 send_packet(3,100,3,0,0x40);assert(sACN_GetSlotsView(1,&out)==2 && out[0]==50);
 sacn_min_prio=101;assert(sACN_GetSlotsView(1,&out)==0);sacn_min_prio=0;
 send_packet(2,200,4,255,0x80);assert(sACN_GetSlotsView(1,&out)==2 && out[0]==50);
 tick=2510;assert(sACN_GetSlotsView(1,&out)==0);
 send_packet(255,100,1,10,0);send_packet(0,100,1,20,0);assert(sACN_GetSlotsView(1,&out)==2 && out[0]==20);
 sacn_universe=2;assert(sACN_GetSlotsView(2,&out)==0);sacn_universe=1;
 send_packet(1,201,1,255,0);assert(sACN_GetSlotsView(1,&out)==0);
 return 0;
}
'''
RELAY = r'''
volatile uint8_t dmxRxBuffer[512];volatile int16_t dmxRxCount=512;volatile _DMX_FLAGS dmxFlags;
uint16_t ArtNet_GetSlotsView(uint16_t u,const uint8_t **p) { (void)u;*p=NULL;return 0; }
uint16_t sACN_GetSlotsView(uint16_t u,const uint8_t **p) { (void)u;*p=NULL;return 0; }
static void relay_tick(uint32_t now) { tick=now; Relay_PulseService1ms(); }
int main(void) {
 InitRelay();dmx_timeout=1000;dmxRxBuffer[0]=255;RelayTask();Relay_PulseService1ms();assert(coils&1);
 tick=10;Relay_ManualEnter();dmx_address=512;RelayTask();tick=39;Relay_PulseService1ms();assert(coils&1);
 tick=40;Relay_PulseService1ms();assert((coils&1)==0);
 tick=70;Relay_PulseService1ms();assert(coils&2);tick=110;Relay_PulseService1ms();assert(coils==0);
 tick=140;Relay_PulseService1ms();Relay_ManualToggle(0);Relay_PulseService1ms();assert(coils&1);
 tick=180;Relay_PulseService1ms();assert(coils==0);
 /* Uscita manuale e perdita DMX: attesa OFF in tempo reale. */
 tick=210;Relay_PulseService1ms();Relay_ManualExit();off_timeout_s=2;dmx_timeout=0;RelayTask();Relay_PulseService1ms();
 tick=2209;Relay_PulseService1ms();assert(coils==0);tick=2210;Relay_PulseService1ms();assert(coils&2);
 tick=2250;Relay_PulseService1ms();assert(coils==0);
 /* Impulso oltre wrap tick. */
 InitRelay();Relay_ManualEnter();Relay_ManualToggle(0);tick=UINT32_MAX-10;Relay_PulseService1ms();assert(coils&1);
 tick=29;Relay_PulseService1ms();assert((coils&1)==0);
 /* Tutte le uscite, setup noto dopo il boot e richieste ripetute. */
 InitRelay();off_timeout_s=0;dmx_timeout=0;dmx_address=1;RelayTask();
 assert(!Relay_ManualActive() && Relay_ManualRevision()==0);
 assert(Relay_ManualSetOutput(0,true)==RELAY_MANUAL_INVALID);
 Relay_ManualEnter();assert(Relay_ManualSetOutput(0,true)==RELAY_MANUAL_UNAVAILABLE);
 relay_tick(0);relay_tick(40);relay_tick(70);assert(coils==0 && Relay_GetOnMask()==0);
 Relay_ManualEnter();assert(Relay_ManualRevision()==1);
 assert(Relay_ManualSetOutput(N_RLY,true)==RELAY_MANUAL_INVALID);
 for (unsigned i=0;i<N_RLY;i++) {
  uint32_t t=71+140*i;
  uint16_t bit=1u<<i;
  assert(Relay_ManualSetOutput(i,true)==RELAY_MANUAL_OK && Relay_GetOnMask()==bit);
  uint32_t rev=Relay_ManualRevision();
  assert(Relay_ManualSetOutput(i,true)==RELAY_MANUAL_OK && Relay_ManualRevision()==rev);
  relay_tick(t);assert(coils==RLY_ON_PIN[i]);
  assert(Relay_ManualSetOutput(i,false)==RELAY_MANUAL_BUSY);
  relay_tick(t+39);assert(coils==RLY_ON_PIN[i]);
  relay_tick(t+40);assert(coils==0 && rlyStatus[i]==ST_ON);
  relay_tick(t+69);assert(Relay_ManualSetOutput(i,false)==RELAY_MANUAL_BUSY);
  relay_tick(t+70);assert(Relay_ManualSetOutput(i,false)==RELAY_MANUAL_OK && Relay_GetOnMask()==0);
  relay_tick(t+70);assert(coils==RLY_OFF_PIN[i]);relay_tick(t+110);
  assert(coils==0 && rlyStatus[i]==ST_OFF);relay_tick(t+139);
 }
 /* In manuale le sorgenti cambiano il target automatico, non le bobine.
    All'uscita viene ripreso il frame più recente. */
 dmx_timeout=1000;dmxRxBuffer[0]=255;RelayTask();relay_tick(2000);assert(coils==0);
 Relay_ManualExit();relay_tick(2001);assert(coils==RLY_ON_PIN[0]);
 relay_tick(2041);relay_tick(2071);assert(Relay_GetOnMask()==1);
 Relay_ManualEnter();assert(Relay_GetOnMask()==1);
 dmx_timeout=0;RelayTask();relay_tick(2072);assert(coils==0 && Relay_GetOnMask()==1);
 Relay_ManualExit();relay_tick(2073);assert(coils==RLY_OFF_PIN[0]);
 InitRelay();assert(!Relay_ManualActive() && Relay_ManualRevision()==0 && coils==0);
 /* La manutenzione termina l'impulso già attivo e differisce quelli nuovi. */
 relay_tick(3000);relay_tick(3040);relay_tick(3070);Relay_ManualEnter();
 assert(Relay_ManualSetOutput(0,true)==RELAY_MANUAL_OK);
 relay_tick(3071);assert(coils==RLY_ON_PIN[0] && Relay_PulseActive());
 Relay_HoldPulses(true);
 assert(Relay_ManualSetOutput(1,true)==RELAY_MANUAL_OK);
 relay_tick(3110);assert(coils==RLY_ON_PIN[0]);
 relay_tick(3111);assert(coils==0 && !Relay_PulseActive());
 relay_tick(3200);assert(coils==0);
 Relay_HoldPulses(false);relay_tick(3201);assert(coils==RLY_ON_PIN[1]);
 return 0;
}
'''
CFG = r'''
int main(void) {
 char json[768],magic[64],ip[16],mask[16],gw[16];uint8_t mode,net,sub;uint16_t uni,prio;bool dhcp;
 assert(cfg_to_json_vars(1,123,0,0,100,false,"192.168.1.20","255.255.255.0","192.168.1.1","ADSW100-001122334455",json,sizeof json));
 assert(json_to_cfg_vars(json,magic,sizeof magic,&mode,&uni,&net,&sub,&prio,&dhcp,ip,mask,gw));
 assert(apply_config_vars(mode,uni,net,sub,prio,dhcp,ip,mask,gw));assert((ip_address&255)==192 && (ip_address>>24)==20);
 char out[16];ip32be_to_str(ip_address,out);assert(strcmp(out,"192.168.1.20")==0);
 uint32_t before=ip_address;assert(!apply_config_vars(1,123,0,0,100,false,"10.0.0.1junk",mask,gw));assert(before==ip_address);
 char *version=strstr(json,"\"ver\":1");version[6]='2';assert(!json_to_cfg_vars(json,magic,sizeof magic,&mode,&uni,&net,&sub,&prio,&dhcp,ip,mask,gw));version[6]='1';
 assert(!cfg_json_valid("{\"ver\":1,\"ver\":1}"));assert(!cfg_json_valid("{}trailing"));
 unsigned v;assert(!json_find_uint("{\"x\":999999999999999999999}","x",&v));
 return 0;
}
'''

DMX = r'''
static UART_Registers registers;
static UART_HandleTypeDef uart={.Instance=&registers};
static void receive(unsigned flags,unsigned value) {registers.ISR=flags;registers.RDR=value;DMX512UARTInterrupt(&uart);registers.ISR&=~USART_ISR_RXNE_RXFNE;}
int main(void) {
 InitDMX512(&uart);tick=10;receive(USART_ISR_FE,0);receive(8,0);receive(8,200);receive(8,210);
 assert(dmxRxBuffer[0]==0);receive(USART_ISR_FE,0);DMX512_Service();assert(dmxRxCount==2 && dmxRxBuffer[0]==200 && dmx_timeout==1000);
 receive(8,0);receive(8,100);receive(USART_ISR_FE,0);DMX512_Service();assert(dmxRxCount==1 && dmxRxBuffer[0]==100 && dmxRxBuffer[1]==0);
 receive(8,0);receive(8,255);receive(USART_ISR_ORE,0);receive(USART_ISR_FE,0);DMX512_Service();assert(dmxRxBuffer[0]==100);
 tick=1010;DMX512_Service();assert(dmx_timeout==0 && dmxRxCount==0 && dmxRxBuffer[0]==0);
 return 0;
}
'''
EE = r'''
int main(void) {
 memset(memory,255,sizeof memory);assert(EE_InitMemory()==HAL_OK);assert(memory[2]==EE_CFG_VERSION && memory[0x1B]==255);
 assert(EE_LoadConfig()==HAL_OK && dmx_address==1 && dmx_mode==2);unsigned count=writes;
 assert(EE_LoadConfig()==HAL_OK && writes==count);
 uint8_t v=0;assert(EE_Write(128,&v,1)==HAL_ERROR && EE_Write(127,&v,2)==HAL_ERROR && EE_Write(0xFA,&v,1)==HAL_ERROR && writes==count);
 fail_read=true;dmx_address=100;assert(EE_LoadConfig()==HAL_ERROR && dmx_address==100);fail_read=false;
 fail_write=true;dmx_address=200;assert(EE_SaveConfig()!=HAL_OK);fail_write=false;
 assert(EE_SaveConfig()==HAL_OK);dmx_address=1;assert(EE_LoadConfig()==HAL_OK && dmx_address==200);
 assert(memory[2]==EE_CFG_VERSION && memory[0x1B]==255 && memory[0xFA]==255);
 lcd_backlight=150;assert(EE_SaveConfig()==HAL_OK);
 uint32_t candidate[CFG_PARAMETER_COUNT];
 for(unsigned i=0;i<CFG_PARAMETER_COUNT;i++) assert(CFG_GetValue((cfg_parameter_t)i,&candidate[i]));
 candidate[CFG_DMX_ADDRESS]=512;
 fail_read=true;count=writes;
 assert(EE_SaveConfigCandidate(candidate, 1u << CFG_DMX_ADDRESS)!=HAL_OK && dmx_address==200 && writes==count);
 fail_read=false;fail_write=true;
 assert(EE_SaveConfigCandidate(candidate, 1u << CFG_DMX_ADDRESS)!=HAL_OK && dmx_address==200);
 fail_write=false;
 ee_nfc_bus_reserved=true;
 assert(EE_SaveConfigCandidate(candidate, 1u << CFG_DMX_ADDRESS)==HAL_BUSY && dmx_address==200);
 ee_nfc_bus_reserved=false;
 assert(EE_SaveConfigCandidate(candidate, 1u << CFG_DMX_ADDRESS)==HAL_OK && dmx_address==200 && lcd_backlight==150);
 assert(EE_LoadConfig()==HAL_OK && dmx_address==512 && lcd_backlight==150);
 /* DHCP può conservare DNS legacy accettato al load ma rifiutato da un SET.
    La patch Source Mode deve cambiare soltanto 0x1A. */
 memset(memory+EE_OFFS_DNS2,0xFF,4);
 assert(EE_LoadConfig()==HAL_OK && dmx_mode==2 && !CFG_ValidateValue(CFG_DNS2,dns2));
 assert(CFG_GetValue(CFG_DNS2,&candidate[CFG_DNS2]));
 uint8_t before[256]; memcpy(before,memory,sizeof before);
 const unsigned sequence[]={3,0,1,2};
 for(unsigned i=0;i<4;i++) {
  candidate[CFG_SOURCE_MODE]=sequence[i];
  unsigned old=dmx_mode;
  assert(EE_SaveConfigCandidate(candidate,1u<<CFG_SOURCE_MODE)==HAL_OK && dmx_mode==old);
  assert(EE_LoadConfig()==HAL_OK && dmx_mode==sequence[i]);
  assert(dmx_port_mode==DMX_PORT_IN && lcd_backlight==150);
  before[EE_OFFS_DMX_MODE]=sequence[i];assert(!memcmp(before,memory,sizeof before));
  count=writes;
  assert(EE_SaveConfigCandidate(candidate,1u<<CFG_SOURCE_MODE)==HAL_OK && writes==count);
 }
 for(unsigned i=1;i<=2;i++) {
  candidate[CFG_DMX_PORT_MODE]=i;
  assert(EE_SaveConfigCandidate(candidate,1u<<CFG_DMX_PORT_MODE)==HAL_OK);
  assert(EE_LoadConfig()==HAL_OK && dmx_port_mode==i && dmx_mode==2);
  before[EE_OFFS_DMX_PORT_MODE]=EE_DMX_PORT_TAG|i;assert(!memcmp(before,memory,sizeof before));
 }
 ee_nfc_meta_t meta={.state=EE_NFC_REQUEST,.revision=10,.request=4,.crc=25};
 assert(EE_NfcStore(&meta)==HAL_OK);
 candidate[CFG_SOURCE_MODE]=3;count=writes;
 assert(EE_SaveConfigCandidate(candidate,1u<<CFG_SOURCE_MODE)==HAL_BUSY && writes==count && dmx_mode==2);
 meta.state=EE_NFC_INIT_TAG;assert(EE_NfcStore(&meta)==HAL_OK);
 assert(EE_SaveConfigCandidate(candidate,1u<<CFG_SOURCE_MODE)==HAL_OK && dmx_mode==2);
 assert(EE_NfcRead(&meta)==1 && meta.state==EE_NFC_LOCAL && meta.revision==11 && meta.request==4 && meta.crc==25);
 assert(EE_LoadConfig()==HAL_OK && dmx_mode==3);
 count=writes;
 assert(EE_SaveConfigCandidate(candidate,1u<<CFG_SOURCE_MODE)==HAL_OK && writes==count);
 nfc_local_live=false;
 candidate[CFG_SOURCE_MODE]=2;injected_read_address=0x28;
 injected_read_status=HAL_BUSY;
 assert(EE_SaveConfigCandidate(candidate,1u<<CFG_SOURCE_MODE)==HAL_BUSY && writes==count && dmx_mode==3);
 injected_read_status=HAL_TIMEOUT;
 assert(EE_SaveConfigCandidate(candidate,1u<<CFG_SOURCE_MODE)==HAL_TIMEOUT && writes==count && dmx_mode==3);
 injected_read_status=HAL_OK;
 assert(EE_SaveConfigCandidate(candidate,1u<<CFG_SOURCE_MODE)==HAL_OK);
 assert(EE_NfcRead(&meta)==1 && meta.state==EE_NFC_LOCAL && meta.revision==12);
 assert(EE_LoadConfig()==HAL_OK && dmx_mode==2);
 nfc_local_live=false;candidate[CFG_SOURCE_MODE]=0;corrupt_readback_after=writes+1;
 /* Prova mirata del read-back finale senza un commit metadati intermedio. */
 memset(memory+0x28,0xFF,16);
 assert(EE_SaveConfigCandidate(candidate,1u<<CFG_SOURCE_MODE)==HAL_ERROR && dmx_mode==2);
 char web_detail[80];EE_FormatCandidateDiagnostics(web_detail,sizeof web_detail);
 assert(strstr(web_detail,"stage=readback") && strstr(web_detail,"verify=0"));
 corrupt_readback_after=0;
 assert(EE_LoadConfig()==HAL_OK && dmx_mode==0);

 return 0;
}
'''

BRAND_EE = r"""
static void expect_preserved(const uint8_t *original) {
 for(unsigned i=0;i<128;i++) if(i!=EE_OFFS_VERSION && i!=EE_OFFS_BRAND && i!=EE_OFFS_MENU_CODE && i!=EE_OFFS_DMX_PORT_MODE) assert(memory[i]==original[i]);
}
int main(void) {
 uint8_t legacy[256];
 memset(memory,255,sizeof memory);assert(EE_LoadConfig()==HAL_ERROR && writes==0);
 assert(EE_InitMemory()==HAL_OK && EE_LoadConfig()==HAL_OK);
 assert(brand==BRAND_AXN && menu_code_required==0);
 assert(memory[EE_OFFS_BRAND]==EE_BRAND_TAG && memory[EE_OFFS_MENU_CODE]==EE_MENU_CODE_TAG);
 dmx_address=407;dmx_mode=3;artnet_universe=12345;sacn_universe=45000;sacn_min_prio=135;
 off_timeout_s=17;proto_priority=5;ip_address=0x12345678;dns1=0x87654321;
 assert(EE_SaveConfig()==HAL_OK);memcpy(legacy,memory,256);
 legacy[EE_OFFS_VERSION]=2;legacy[EE_OFFS_BRAND]=255;legacy[EE_OFFS_MENU_CODE]=255;
 for(unsigned version=0;version<256;version++) {
  memcpy(memory,legacy,256);memory[2]=version;uint8_t original[128];memcpy(original,memory,128);
  assert(EE_LoadConfig()==HAL_OK && brand==BRAND_VIDELIO && menu_code_required==1);
  assert(dmx_address==407 && dmx_mode==3 && artnet_universe==12345 && sacn_universe==45000 && sacn_min_prio==135);
  assert(off_timeout_s==17 && proto_priority==5 && ip_address==0x12345678 && dns1==0x87654321);
  expect_preserved(original);unsigned n=writes;assert(EE_LoadConfig()==HAL_OK && writes==n);
 }
 /* Guasto a ogni operazione I/O della migrazione, compresi read-back e commit. */
 bool reached_end=false;
 for(int cut=0;cut<40;cut++) {
  memcpy(memory,legacy,256);brand=BRAND_AXN;menu_code_required=1;io_count=0;fail_at=cut;
  HAL_StatusTypeDef st=EE_LoadConfig();unsigned operations=io_count;fail_at=-1;
  expect_preserved(legacy);
  if(st==HAL_OK) {assert(brand==BRAND_VIDELIO && menu_code_required==1);}
  else {assert(brand==BRAND_AXN && menu_code_required==1);}
  assert(EE_LoadConfig()==HAL_OK && brand==BRAND_VIDELIO && menu_code_required==1);
  expect_preserved(legacy);unsigned n=writes;assert(EE_LoadConfig()==HAL_OK && writes==n);
  if(operations<=(unsigned)cut) {reached_end=true;break;}
 }
 assert(reached_end);
 for(unsigned id=0;id<BRAND_COUNT;id++) for(unsigned code=0;code<2;code++) {
  if(id==BRAND_GENERIC && code) {assert(EE_SaveIdentity(id,code)==HAL_ERROR);continue;}
  uint8_t active_brand=brand,active_code=menu_code_required;
  assert(EE_SaveIdentity(id,code)==HAL_OK);assert(brand==active_brand && menu_code_required==active_code);
  assert(EE_LoadConfig()==HAL_OK && brand==id && menu_code_required==code);
  assert(strcmp(Brand_Current()->model,id==BRAND_VIDELIO?"ADSW100":"NODIM01")==0);expect_preserved(legacy);
 }
 active_proto=2;dmx_address=408;assert(EE_SaveIdentity(BRAND_AXN,1)==HAL_OK);assert(active_proto==2 && dmx_address==408);dmx_address=407;
 /* Tutte le transizioni ammesse restano recuperabili dopo un errore I2C,
    incluso Generic/OFF senza stati pendenti Generic/ON. */
 for(unsigned from=0;from<BRAND_COUNT;from++) for(unsigned fc=0;fc<2;fc++) {
  if(!Brand_IsIdentityValid(from,fc)) continue;
  assert(EE_SaveIdentity(from,fc)==HAL_OK && EE_LoadConfig()==HAL_OK);
  uint8_t original[256];memcpy(original,memory,256);
  for(unsigned to=0;to<BRAND_COUNT;to++) for(unsigned tc=0;tc<2;tc++) {
   if(!Brand_IsIdentityValid(to,tc))continue;
   for(int cut=0;cut<40;cut++) {
    memcpy(memory,original,256);io_count=0;fail_at=cut;
    (void)EE_SaveIdentity(to,tc);unsigned operations=io_count;fail_at=-1;
    expect_preserved(original);assert(EE_LoadConfig()==HAL_OK && Brand_IsIdentityValid(brand,menu_code_required));
    unsigned before=writes;assert(EE_LoadConfig()==HAL_OK && writes==before);
    if(operations<=(unsigned)cut) break;
   }
  }
 }
 assert(EE_SaveIdentity(BRAND_AXN,1)==HAL_OK && EE_LoadConfig()==HAL_OK);
 unsigned n=writes;assert(EE_SaveIdentity(3,0)==HAL_ERROR && EE_SaveIdentity(255,1)==HAL_ERROR && EE_SaveIdentity(0,2)==HAL_ERROR && writes==n);
 for(unsigned raw=0;raw<256;raw++) {
  if(raw>=EE_BRAND_TAG && raw<EE_BRAND_TAG+BRAND_COUNT) continue;
  memory[EE_OFFS_BRAND]=raw;assert(EE_LoadConfig()==HAL_ERROR && writes==n);
 }
 memory[EE_OFFS_BRAND]=EE_BRAND_TAG;
 for(unsigned raw=0;raw<256;raw++) {
  if(raw==EE_MENU_CODE_TAG || raw==(EE_MENU_CODE_TAG|1)) continue;
  memory[EE_OFFS_MENU_CODE]=raw;assert(EE_LoadConfig()==HAL_ERROR && writes==n);
 }
 memory[EE_OFFS_MENU_CODE]=EE_MENU_CODE_TAG;memory[2]=4;assert(EE_LoadConfig()==HAL_ERROR && writes==n);
 memcpy(memory,legacy,256);memory[0]=0;assert(EE_LoadConfig()==HAL_ERROR && writes==n);
 return 0;
}
"""

UI = r"""
int main(void) {
 memset(memory,255,sizeof memory);assert(EE_InitMemory()==HAL_OK && EE_LoadConfig()==HAL_OK);
 menu_code_required=0;g_ui.state=UI_HOME;UI_RequestMenu();assert(g_ui.state==UI_MENU && g_ui.sel==0);
 menu_code_required=1;g_ui.state=UI_HOME;UI_RequestMenu();assert(g_ui.state==UI_PAGE_UNLOCK);
 s_unlock_digits[0]=UNLOCK_CODE_1;s_unlock_digits[1]=UNLOCK_CODE_2;s_unlock_digits[2]=UNLOCK_CODE_3;s_unlock_digits[3]=UNLOCK_CODE_4;s_unlock_pos=3;
 handle_page_unlock_event(EVT_BTN_SHORT);assert(g_ui.state==UI_MENU);
 UI_RequestMenu();s_unlock_pos=3;handle_page_unlock_event(EVT_BTN_SHORT);assert(g_ui.state==UI_HOME);
 /* System Setup conserva i quattro campi originali: nessun edit identità. */
 uint8_t saved_brand=brand,saved_code=menu_code_required;
 g_ui.editing=false;s_sys_sel=0;
 for(unsigned i=0;i<8;i++) {handle_page_sys_event(EVT_ENC_RIGHT);assert(s_sys_sel<4);}
 assert(brand==saved_brand && menu_code_required==saved_code);
 assert(EE_SaveIdentity(BRAND_VIDELIO,1)==HAL_OK && EE_LoadConfig()==HAL_OK);
 dmx_address=100;assert(EE_SaveConfig()==HAL_OK);
 assert(EE_ResetUserMemory()==HAL_OK && EE_LoadConfig()==HAL_OK);
 assert(brand==BRAND_VIDELIO && menu_code_required==1 && dmx_address==1);
 /* Menu DMX: candidato, annullamento, persistenza e universi condivisi. */
 s_dmx_sel=1;g_ui.editing=false;g_ui.state=UI_PAGE_DMX;
 handle_page_dmx_event(EVT_BTN_SHORT);handle_page_dmx_event(EVT_ENC_RIGHT);assert(dmx_port_mode==0);
 handle_page_dmx_event(EVT_BTN_LONG);assert(dmx_port_mode==0);
 handle_page_dmx_event(EVT_BTN_SHORT);handle_page_dmx_event(EVT_ENC_RIGHT);handle_page_dmx_event(EVT_BTN_SHORT);
 assert(dmx_port_mode==1 && EE_LoadConfig()==HAL_OK && dmx_port_mode==1);
 s_dmx_sel=2;handle_page_dmx_event(EVT_BTN_SHORT);for(unsigned i=0;i<3;i++)handle_page_dmx_event(EVT_ENC_RIGHT);handle_page_dmx_event(EVT_BTN_SHORT);
 assert(artnet_universe==3 && sacn_universe==1);
 s_dmx_sel=1;handle_page_dmx_event(EVT_BTN_SHORT);handle_page_dmx_event(EVT_ENC_RIGHT);handle_page_dmx_event(EVT_BTN_SHORT);
 assert(dmx_port_mode==2);s_dmx_sel=2;handle_page_dmx_event(EVT_BTN_SHORT);handle_page_dmx_event(EVT_ENC_RIGHT);handle_page_dmx_event(EVT_BTN_SHORT);
 assert(sacn_universe==2 && artnet_universe==3 && EE_LoadConfig()==HAL_OK && dmx_port_mode==2);
 /* Il pannello segue ingresso/uscita Web e può cambiare target o uscire. */
 g_ui.state=UI_HOME;Relay_ManualEnter();assert(SyncManualPage() && g_ui.state==UI_PAGE_MANUAL);
 handle_page_manual_event(EVT_ENC_RIGHT);handle_page_manual_event(EVT_BTN_SHORT);
 assert(s_manual_sel==1 && Relay_GetOnMask()==2);
 handle_page_manual_event(EVT_BTN_LONG);assert(g_ui.state==UI_HOME && !Relay_ManualActive());
 Relay_ManualEnter();assert(SyncManualPage());Relay_ManualExit();
 assert(SyncManualPage() && g_ui.state==UI_HOME);
 g_ui.state=UI_PAGE_MANUAL_CONFIRM;s_manual_confirm_sel=1;
 handle_page_manual_confirm_event(EVT_BTN_SHORT);
 assert(Relay_ManualActive() && g_ui.state==UI_PAGE_MANUAL);
 handle_page_manual_event(EVT_BTN_LONG);assert(!Relay_ManualActive());
 return 0;
}
"""

def ui_functions():
    """Compila le funzioni reali isolate con mock."""
    source = (ROOT/'Core/Src/user_interface.c').read_text()
    text = r"""
#include "user_interface.h"
static struct { ui_state_t state;bool editing,force_redraw;uint8_t sel; } g_ui;
static uint8_t s_unlock_pos,s_unlock_digits[4],s_sys_sel,s_dmx_sel;
static uint8_t s_manual_sel,s_manual_confirm_sel;
static uint32_t s_dmx_edit_value;
static void LCD_DrawToast(const char *s) {(void)s;}
static void LCD_EditMarker(uint8_t r,bool e) {(void)r;(void)e;}
static void HardFactoryReset(bool preserve) {assert(preserve);}
static bool manual_active;
static uint16_t manual_mask;
bool Relay_ManualActive(void) {return manual_active;}
uint16_t Relay_GetOnMask(void) {return manual_mask;}
void Relay_ManualEnter(void) {manual_active=true;manual_mask=0;}
void Relay_ManualExit(void) {manual_active=false;}
void Relay_ManualToggle(uint8_t index) {manual_mask^=1u<<index;}
"""
    for signature in ['static void UI_RequestMenu(void)', 'static void handle_page_unlock_event(ui_event_t ev)',
                      'static void handle_page_sys_event(ui_event_t ev)', 'static cfg_parameter_t UI_DmxParameter(void)',
                      'static void handle_page_dmx_event(ui_event_t ev)', 'static bool SyncManualPage(void)',
                      'static void handle_page_manual_confirm_event(ui_event_t ev)',
                      'static void handle_page_manual_event(ui_event_t ev)']:
        start = source.index(signature)
        end = source.index('{', start)
        depth = 1
        end += 1
        while depth:
            if source[end] == '{': depth += 1
            elif source[end] == '}': depth -= 1
            end += 1
        text += source[start:end]+'\n'
    return text

CDC_MOCK = r"""
#undef USB_Printf
#define USBD_STATE_CONFIGURED 1
#define USBD_OK 0
#define USBD_BUSY 1
typedef struct {uint32_t TxState;} USBD_CDC_HandleTypeDef;
typedef struct {uint8_t dev_state;void *pClassData;} USBD_HandleTypeDef;
static USBD_CDC_HandleTypeDef cdc;
USBD_HandleTypeDef hUsbDeviceFS={USBD_STATE_CONFIGURED,&cdc};
static char sent[256];
static unsigned tx_calls;
static bool mock_nfc_enabled=true;
void NFC_SetEnabled(bool enabled) {mock_nfc_enabled=enabled;}
void Startup_FormatDiagnostics(char *out,size_t capacity) {snprintf(out,capacity,"boot=mock\r\n");}
void WebServer_FormatDiagnostics(char *out,size_t capacity) {snprintf(out,capacity,"web=mock\r\n");}
void NFC_FormatLiveDiagnostics(char *out,size_t capacity) {snprintf(out,capacity,"i2c=mock\r\n");}
void NFC_FormatBusDiagnostics(char *out,size_t capacity) {snprintf(out,capacity,"i2c=mock\r\n");}
void NFC_FormatDiagnostics(char *out,size_t capacity) {snprintf(out,capacity,"nfc=mock\r\n");}
void RDM_FormatDiagnostics(char *out,size_t capacity) {snprintf(out,capacity,"rdm=1 uid=17FA:A3010203 rx=0 late=0\r\n");}
void DMX512_FormatDiagnostics(char *out,size_t capacity) {snprintf(out,capacity,"ms=30000 tx=0 bus=0 pending=0 de=0\r\n");}
static uint8_t CDC_Transmit_FS(uint8_t *b,uint16_t n) {
 if(cdc.TxState)return USBD_BUSY;
 assert(n<sizeof sent);memcpy(sent,b,n);sent[n]=0;cdc.TxState=1;tx_calls++;return USBD_OK;
}
"""
CDC = r"""
static void command(const char *line,const char *expected) {
 cdc.TxState=0;unsigned before=writes;
 USB_Debug_OnRxBytes((const uint8_t *)line,(uint32_t)strlen(line));assert(writes==before);
 USB_ServiceTask();assert(s_service_response_pending);USB_ServiceTask();assert(strcmp(sent,expected)==0);
 cdc.TxState=0;
}
int main(void) {
 memset(memory,255,sizeof memory);assert(EE_InitMemory()==HAL_OK && EE_LoadConfig()==HAL_OK);
 assert(brand==BRAND_AXN && menu_code_required==0);tick=1;
 command("brand?\r\n","brand=0\r\n");command("menu_code?\n","menu_code=0\r\n");
 unsigned diagnostic_writes=writes;
 command("nfc=0\n","OK VOLATILE CHECK i2c?\r\n");assert(!mock_nfc_enabled);
 command("i2c?\n","i2c=mock\r\n");command("boot?\n","boot=mock\r\n");
 char ee_diag[256];EE_FormatDiagnostics(ee_diag,sizeof ee_diag);command("ee?\n",ee_diag);command("web?\n","web=mock\r\n");
 command("nfc=1\n","OK VOLATILE CHECK i2c?\r\n");assert(mock_nfc_enabled && writes==diagnostic_writes);
 /* Reader boot: query consumate senza essere interpretate come token/setter. */
 char boot_line[160];mock_time_progress=true;
 USB_Debug_OnRxBytes((const uint8_t *)"boot?\n",6);
 assert(USB_ReadLineTimeout(boot_line,sizeof boot_line,50)==0 && !strcmp(sent,"boot=mock\r\n"));
 cdc.TxState=0;
 USB_Debug_OnRxBytes((const uint8_t *)"FGM001122334455\n",16);
 assert(USB_ReadLineTimeout(boot_line,sizeof boot_line,50)==15 && !strcmp(boot_line,"FGM001122334455"));
 USB_Debug_OnRxBytes((const uint8_t *)"nfc=0\n",6);
 assert(USB_ReadLineTimeout(boot_line,sizeof boot_line,50)==5 && mock_nfc_enabled);
 assert(writes==diagnostic_writes);mock_time_progress=false;

 command("brand=1\n","OK REBOOT\r\n");assert(brand==BRAND_AXN && menu_code_required==0);
 command("brand?\n","brand=1\r\n");command("menu_code?\n","menu_code=1\r\n");
 command("menu_code=0\n","OK REBOOT\r\n");command("menu_code?\n","menu_code=0\r\n");
 command("brand=2\n","OK REBOOT\r\n");command("menu_code=1\n","ERROR\r\n");
 command("brand=0\n","OK REBOOT\r\n");command("menu_code?\n","menu_code=0\r\n");
 command("menu_code=1\n","OK REBOOT\r\n");assert(EE_LoadConfig()==HAL_OK && menu_code_required==1);
 unsigned before=writes;command("brand=3\n","ERROR\r\n");command("brand=-1\n","ERROR\r\n");
 command("brand=9999999999\n","ERROR\r\n");command("menu_code=2\n","ERROR\r\n");assert(writes==before);
 command("brand=001\n","OK REBOOT\r\n");command("menu_code?\n","menu_code=1\r\n");
 fail_write=true;command("brand=0\n","ERROR\r\n");fail_write=false;command("brand?\n","brand=1\r\n");
 fail_read=true;command("brand?\n","ERROR\r\n");fail_read=false;
 char overflow[220];memset(overflow,'X',sizeof overflow);memcpy(overflow+200,"brand=0\n",8);overflow[208]=0;
 before=writes;command(overflow,"ERROR\r\n");assert(writes==before);
 const uint8_t nul[]={'b','r','a','n','d','=','0',0,'\n'};USB_Debug_OnRxBytes(nul,sizeof nul);USB_ServiceTask();USB_ServiceTask();assert(strcmp(sent,"ERROR\r\n")==0);cdc.TxState=0;
 tick=29999;command("brand=0\n","OK REBOOT\r\n");
 /* Frammenti completi soltanto al limite: rifiutati. */
 USB_Debug_OnRxBytes((const uint8_t *)"brand=",6);USB_ServiceTask();assert(!s_service_response_pending);
 tick=30000;USB_Debug_OnRxBytes((const uint8_t *)"1\n",2);before=writes;USB_ServiceTask();USB_ServiceTask();assert(strcmp(sent,"LOCKED\r\n")==0 && writes==before);cdc.TxState=0;
 command("brand=2\n","LOCKED\r\n");command("menu_code=1\n","LOCKED\r\n");
 command("brand?\n","brand=0\r\n");command("menu_code?\n","menu_code=0\r\n");
 command("rdm?\n","rdm=1 uid=17FA:A3010203 rx=0 late=0\r\n");
 command("rdm_phy?\n","ms=30000 tx=0 bus=0 pending=0 de=0\r\n");
 hUsbDeviceFS.dev_state=0;USB_ServiceTask();hUsbDeviceFS.dev_state=USBD_STATE_CONFIGURED;
 tick=1;command("brand=1\n","LOCKED\r\n"); /* Simula wrap: finestra non riaperta. */
 /* BUSY non perde la risposta e non permette a log di scavalcarla. */
 USB_Debug_OnRxBytes((const uint8_t *)"brand?\n",7);USB_ServiceTask();unsigned sends=tx_calls;
 cdc.TxState=1;USB_ServiceTask();USB_Send("debug");assert(tx_calls==sends && s_service_response_pending);
 cdc.TxState=0;USB_ServiceTask();assert(strcmp(sent,"brand=0\r\n")==0);
 return 0;
}
"""

NODE_RDM = r"""
struct netif gnetif;
static uint8_t art_levels[512],sac_levels[512];
static bool art_valid=true,sac_valid=true;
uint16_t ArtNet_GetSlotsView(uint16_t universe,const uint8_t **p) {(void)universe;*p=art_valid?art_levels:NULL;return art_valid?512:0;}
uint16_t sACN_GetSlotsView(uint16_t universe,const uint8_t **p) {(void)universe;*p=sac_valid?sac_levels:NULL;return sac_valid?512:0;}
static UART_Registers registers;
static UART_HandleTypeDef uart={.Instance=&registers};
static uint64_t time_us;
static void advance_us(unsigned us) {time_us+=us;DWT->CYCCNT=(uint32_t)(time_us*480u);tick=(uint32_t)(time_us/1000);}
static void expire_tim7(void) {
 TIM7->CNT=0;
 if(TIM7->CR1&TIM_CR1_OPM)TIM7->CR1&=~TIM_CR1_CEN;
 TIM7->SR|=TIM_SR_UIF;TIM7_IRQHandler();
}
/* STM32: ARR=0 ferma il contatore, anche con CEN=1; OPM spegne CEN a UIF. */
static void timer(void) {
 if(!(TIM7->CR1&TIM_CR1_CEN) || !TIM7->ARR){advance_us(1000);return;}
 unsigned period=TIM7->ARR+1;advance_us(period);expire_tim7();
}
static void receive(unsigned flags,unsigned value) {registers.ISR=flags;registers.RDR=value;DMX512UARTInterrupt(&uart);registers.ISR&=~USART_ISR_RXNE_RXFNE;}
static void finish_tx(void) {
 unsigned guard=0;
 while(tx_state && tx_state!=3 && ++guard<10) timer();assert(tx_state==3);
 while(tx_state==3) {registers.ISR=USART_ISR_TXE_TXFNF;DMX512UARTInterrupt(&uart);advance_us(44);}
 assert(tx_state==4);receive(USART_ISR_TC,0);assert(tx_state==0 && !(coils&RDM_DIR_Pin));
}
static uint8_t request[257];
static unsigned build(unsigned pid,unsigned cc,const uint8_t *payload,unsigned count,bool broadcast) {
 memset(request,0,sizeof request);request[0]=0xCC;request[1]=1;request[2]=24+count;
 if(broadcast)memset(request+3,255,6);else memcpy(request+3,uid,6);
 request[9]=0x17;request[10]=0xFA;request[14]=1;request[15]=7;request[16]=1;
 request[20]=cc;PutWord(request+21,pid);request[23]=count;if(count)memcpy(request+24,payload,count);
 uint16_t sum=0;for(unsigned i=0;i<request[2];i++)sum+=request[i];PutWord(request+request[2],sum);return request[2]+2;
}
static void transact(unsigned pid,unsigned cc,const uint8_t *payload,unsigned count) {
 unsigned n=build(pid,cc,payload,count,false);RDM_Receive(request,n,DMX512_Cycles());assert(tx_state);finish_tx();RDM_Task();assert(RDM_PacketValid(tx_data,tx_count));
}
static void wire_transact(unsigned pid,unsigned cc,const uint8_t *payload,unsigned count) {
 unsigned length=build(pid,cc,payload,count,false);advance_us(200);receive(USART_ISR_FE,0);
 for(unsigned i=0;i<length;i++){advance_us(44);receive(USART_ISR_RXNE_RXFNE,request[i]);}
 DMX512_Service();assert(tx_state);finish_tx();assert(RDM_PacketValid(tx_data,tx_count));
}

/* Invio reale ISR, con TN che attraversa il wrap a 8 bit. */
static uint8_t soak_tn;
static void soak_receive(unsigned pid,unsigned cc,const uint8_t *payload,unsigned count,bool broadcast) {
 unsigned n=build(pid,cc,payload,count,broadcast);request[15]=soak_tn++;
 uint16_t sum=0;for(unsigned i=0;i<request[2];i++)sum+=request[i];PutWord(request+request[2],sum);
 advance_us(200);receive(USART_ISR_FE,0);
 for(unsigned i=0;i<n;i++){advance_us(44);receive(USART_ISR_RXNE_RXFNE,request[i]);}
 DMX512_Service();
}
static void discovery_cycle(void) {
 uint8_t range[12]={0};memset(range+6,255,6);
 soak_receive(3,0x10,NULL,0,true);assert(!muted && !tx_state);
 soak_receive(1,0x10,range,12,true);assert(tx_state==5);finish_tx();assert(tx_count==24);
 soak_receive(2,0x10,NULL,0,false);assert(tx_state);finish_tx();assert(muted);
 assert((registers.CR1&USART_CR1_RE) && (registers.CR1&USART_CR1_RXNEIE_RXFNEIE) && !(coils&RDM_DIR_Pin));
}
/* Golden URC01 INITIATE: envelope/CRC16 BE, descriptor SDI1 LE. */
static void update_put_le(uint8_t *p,uint32_t value) {
 for(unsigned j=0;j<4u;j++)p[j]=(uint8_t)(value>>(8u*j));
}
/* Inietta l'IRQ di fine finestra durante il payload, anche se il primo BREAK
   arriva vicino alla fine del MARK. Il modello non simula il livello A/B. */
static void update_delay(unsigned delay, uint64_t *expiry) {
 if(*expiry && time_us+delay>=*expiry){
  unsigned before=(unsigned)(*expiry-time_us);
  advance_us(before);delay-=before;*expiry=0;
  assert(bus_state==BUS_UPDATE_RX);
  expire_tim7();assert(DMX512_UpdateRxReady() && bus_state==BUS_UPDATE_RX);
 }
 advance_us(delay);
}
static void update_frame_send_at_window(const uint8_t *slots, unsigned count, uint64_t expiry) {
 /* URC01 attuale usa 8 us di pre-MARK, 120 us di BREAK, 16 us di MAB e slot da 44 us. */
 update_delay(8u+40u,&expiry);receive(USART_ISR_FE,0);
 update_delay(80u+16u+44u,&expiry);receive(USART_ISR_RXNE_RXFNE,DMX_FW_START_CODE);
 for(unsigned i=0;i<count;i++){
  update_delay(44u,&expiry);receive(USART_ISR_RXNE_RXFNE,slots[i]);
 }
 assert(!expiry);
 registers.ISR=0;DMX512_Service();advance_us(100000u);
}
static void update_frame_send(const uint8_t *slots, unsigned count) {
 update_frame_send_at_window(slots,count,0u);
}
static void update_entry_tests(void) {
 uint8_t slots[86]={2,6,1,0,86,1,0,1,7,0,0,0,96,1,0,0,6,0x9A,0x12,0x34};
 uint8_t *d=slots+20;
 memset(d,255,64);memcpy(d,"SDI1",4);
 d[4]=1;d[5]=0;d[6]=64;d[7]=0;
 const uint32_t fields[]={96,1,APP_START,APP_VECTOR_OFFSET,APP_VECTOR_TABLE_BYTES+2,0x00010600,0,1,APP_COMMIT_OFFSET,APP_COMMIT_SLOT_SIZE};
 for(unsigned i=0;i<sizeof fields/sizeof fields[0];i++)update_put_le(d+8+4*i,fields[i]);
 update_put_le(d+60,ImageCRC32_Calculate(d,60));
 PutWord(slots+84,DmxFW_CRC16(0xFFFFu,slots,84));
 for(unsigned role=0;role<3;role++) for(unsigned long_window=0;long_window<(role?2u:1u);long_window++){
  InitDMX512(&uart);dmx_port_mode=role;registers.ISR=0;DMX512_Service();
  update_reset_calls=0;update_armed=false;
  update_frame_send(slots,40);
  slots[13]=2;PutWord(slots+84,DmxFW_CRC16(0xFFFFu,slots,84));update_frame_send(slots,86);
  slots[13]=1;PutWord(slots+84,DmxFW_CRC16(0xFFFFu,slots,84));
  assert(!update_reset_calls && !update_initiates);
  if(role){
   advance_us(2100000);timer();assert(tx_state && (coils&RDM_DIR_Pin));
   assert(!(registers.CR1&USART_CR1_RE));
   assert(!DMX512_UpdateRxReady());
   listen_phase=long_window?31u:0u;
   finish_tx();assert(DMX512_UpdateRxReady());
   assert(registers.CR1&USART_CR1_RE);
   assert(registers.CR1&USART_CR1_RXNEIE_RXFNEIE);
   assert(registers.CR3&USART_CR3_EIE);
   assert(TIM7->ARR==3999u);
   uint64_t fc=time_us;
   unsigned window=long_window?20000u:4000u;
   if(long_window) while(time_us-fc<19000u){timer();assert(DMX512_UpdateRxReady());}
   advance_us(window-300u-(unsigned)(time_us-fc));
   update_frame_send_at_window(slots,86u,fc+window);
   assert(!update_reset_calls && update_initiates==1u && DMX512_UpdateRxReady());
  }
  for(unsigned i=role?1u:0u;i<7u;i++){
   update_frame_send(slots,86);timer();assert(!tx_state && !(coils&RDM_DIR_Pin));
  }
  assert(!update_reset_calls && update_initiates==7);
  slots[85]^=1;update_frame_send(slots,86);slots[85]^=1;
  assert(!update_initiates && !update_reset_calls);
  for(unsigned i=0;i<7;i++)update_frame_send(slots,86);
  assert(!update_reset_calls);
  update_frame_send(slots,86);
  assert(update_reset_calls==1 && !update_armed && !tx_state && !(coils&RDM_DIR_Pin));
  assert(update_pulses_held);
  advance_us(500000);DMX512_Service();assert(!update_pulses_held);
  if(role){timer();assert(tx_state);finish_tx();}
 }
 puts("DMX update app: RX a DE basso, fine finestra 4/20 ms durante INITIATE, ripresa e reset senza encoder PASS");
}
static void rdm_long_run(void) {
 setbuf(stdout,NULL);
 dmx_port_mode=0;InitDMX512(&uart);RDM_Init();time_us=0;advance_us(0);
 advance_us(600000000);discovery_cycle();
 assert(tick>=600000);printf("RDM SOAK quiet: uptime=%lu ms, discovery OK after 10 minutes\n",(unsigned long)tick);
 advance_us(600000000);DMX512_Service();assert(muted);discovery_cycle();
 printf("RDM SOAK muted idle: UN_MUTE works after another 10 minutes, no automatic mute reset\n");
 time_us=0;advance_us(0);InitDMX512(&uart);RDM_Init();
 for(unsigned second=0;second<600;second++) {
  advance_us(1000000);DMX512_Service();
  if(second%3==0)discovery_cycle();
  soak_receive(0x0060,0x20,NULL,0,false);assert(tx_state);finish_tx();
 }
 assert(tick>=600000);printf("RDM SOAK periodic: uptime=%lu ms, requests=%lu, discovery cycles=200 OK\n",(unsigned long)tick,(unsigned long)valid_requests);
 /* DMX continuo e discovery sullo stesso ingresso per oltre dieci minuti. */
 time_us=0;advance_us(0);InitDMX512(&uart);RDM_Init();
 for(unsigned frame=0;frame<15000;frame++) {
  advance_us(176);receive(USART_ISR_FE,0);advance_us(16);receive(USART_ISR_RXNE_RXFNE,0);
  for(unsigned slot=0;slot<512;slot++){advance_us(44);receive(USART_ISR_RXNE_RXFNE,(uint8_t)(frame+slot));}
  advance_us(176);receive(USART_ISR_FE,0);DMX512_Service();
  assert(dmxRxCount==512 && dmx_timeout && dmxRxBuffer[0]==(uint8_t)frame);
  assert((registers.CR1&USART_CR1_RE) && (registers.CR1&USART_CR1_RXNEIE_RXFNEIE) && !(coils&RDM_DIR_Pin));
  if(frame%75==0)discovery_cycle();
  advance_us(18000);DMX512_Service();
 }
 assert(tick>=600000);printf("DMX/RDM SOAK mixed: uptime=%lu ms, 15000 DMX frames and 200 discovery cycles OK\n",(unsigned long)tick);
 time_us=0;advance_us(0);InitDMX512(&uart);RDM_Init();
 for(unsigned i=0;i<70000;i++) {
  uint8_t address[2]={0,(uint8_t)(1+i%200)};
  soak_receive(0x00F0,(i&1)?0x20:0x30,(i&1)?NULL:address,(i&1)?0:2,false);assert(tx_state);finish_tx();
  if(i%1000==0)discovery_cycle();
 }
 assert(valid_requests>65536);printf("RDM SOAK volume: uptime=%lu ms, requests=%lu, TN and 16-bit thresholds crossed OK\n",(unsigned long)tick,(unsigned long)valid_requests);
 time_us=((uint64_t)UINT32_MAX-2000u)*1000u;advance_us(0);InitDMX512(&uart);RDM_Init();
 for(unsigned i=0;i<2000;i++) {soak_receive(0x0060,0x20,NULL,0,false);assert(tx_state);finish_tx();}
 assert(tick<10000u);discovery_cycle();printf("RDM SOAK tick wrap: HAL_GetTick wrap and discovery OK\n");
 /* Pacchetto completo con BUSY transitorio: conservare la richiesta
    fino alla linea libera senza perdere discovery, GET o SET. Gli 8 us
    sono uno stimolo del mock, non una misura dei bit di stop hardware. */
 time_us=0;advance_us(0);InitDMX512(&uart);RDM_Init();
 for(unsigned attempt=0;attempt<100;attempt++) {
  uint8_t address[2]={0,77},range[12]={0};memset(range+6,255,6);
  unsigned kind=attempt%3;
  unsigned bytes=build(kind==2?1:kind?0x00F0:0x0060,kind==2?0x10:kind?0x30:0x20,
                       kind==2?range:kind?address:NULL,kind==2?12:kind?2:0,kind==2);
  advance_us(200);receive(USART_ISR_FE,0);
  for(unsigned i=0;i<bytes;i++){advance_us(44);receive(USART_ISR_RXNE_RXFNE | (i+1==bytes?USART_ISR_BUSY:0),request[i]);}
  uint32_t valid_before=valid_requests,deferred_before=rx_deferred;
  DMX512_Service();assert(!tx_state && rdm_ready && valid_requests==valid_before && rx_deferred==deferred_before+1);
  advance_us(8);registers.ISR=0;DMX512_Service();assert(tx_state);finish_tx();
 }
 /* BUSY che persiste oltre la deadline: niente risposta tardiva o blocco. */
 unsigned busy_bytes=build(0x0060,0x20,NULL,0,false);advance_us(200);receive(USART_ISR_FE,0);
 for(unsigned i=0;i<busy_bytes;i++){advance_us(44);receive(USART_ISR_RXNE_RXFNE | (i+1==busy_bytes?USART_ISR_BUSY:0),request[i]);}
 DMX512_Service();assert(rdm_ready);advance_us(5000);DMX512_Service();assert(!rdm_ready && !tx_state);
 registers.ISR=0;soak_receive(0x0060,0x20,NULL,0,false);assert(tx_state);finish_tx();
 printf("RDM BUSY pending: 100 GET/SET/discovery retained until idle, timeout and retry recovered\n");
 /* Oracolo del difetto: UN_MUTE senza risposta, poi nuovo BREAK prima del main. */
 discovery_cycle();assert(muted);
 unsigned n=build(3,0x10,NULL,0,true);advance_us(200);receive(USART_ISR_FE,0);
 for(unsigned i=0;i<n;i++){advance_us(44);receive(8,request[i]);}
 assert(rdm_ready);advance_us(200);receive(USART_ISR_FE,0);receive(8,0xCC);
 DMX512_Service();assert(!muted); /* Deve agire anche se non puo' rispondere. */
 receive(USART_ISR_ORE,0);DMX512_Service();
 discovery_cycle();assert(muted);
 n=build(3,0x10,NULL,0,true);advance_us(200);receive(USART_ISR_FE,0);
 for(unsigned i=0;i<n;i++){advance_us(44);receive(8,request[i]);}
 advance_us(5000);DMX512_Service();assert(!muted); /* Broadcast senza deadline di risposta. */
 printf("RDM regression: delayed/pipelined broadcast UN_MUTE recovered without reset\n");
 discovery_cycle();assert(muted);
 /* Due pacchetti completi prima del main: vecchio GET e successivo UN_MUTE. */
 n=build(0x0060,0x20,NULL,0,false);advance_us(200);receive(USART_ISR_FE,0);
 for(unsigned i=0;i<n;i++){advance_us(44);receive(8,request[i]);}
 n=build(3,0x10,NULL,0,true);advance_us(200);receive(USART_ISR_FE,0);
 for(unsigned i=0;i<n;i++){advance_us(44);receive(8,request[i]);}
 DMX512_Service();if(tx_state)finish_tx();DMX512_Service();assert(!muted);
 receive(USART_ISR_ORE,0);DMX512_Service();discovery_cycle();assert(muted);
 uint32_t dropped_before=rx_dropped;
 for(unsigned queued=0;queued<3;queued++) {
  uint8_t range[12]={0};memset(range+6,255,6);
  n=build(queued<2?3:1,0x10,queued<2?NULL:range,queued<2?0:12,true);
  advance_us(200);receive(USART_ISR_FE,0);
  for(unsigned i=0;i<n;i++){advance_us(44);receive(8,request[i]);}
 }
 assert(rx_dropped==dropped_before+1);
 DMX512_Service();DMX512_Service();assert(!muted && !rdm_ready && !rdm_next_ready);
 discovery_cycle();printf("RDM FIFO: two UN_MUTE retained, third packet counted, discovery retry OK\n");
 n=build(3,0x10,NULL,0,false);advance_us(200);receive(USART_ISR_FE,0);
 for(unsigned i=0;i<n;i++){advance_us(44);receive(8,request[i]);}
 advance_us(5000);DMX512_Service();assert(!muted && !tx_state);
 receive(USART_ISR_ORE,0);discovery_cycle();assert(muted);
 n=build(3,0x10,NULL,0,true);request[n-1]^=1;advance_us(200);receive(USART_ISR_FE,0);
 for(unsigned i=0;i<n;i++){advance_us(44);receive(8,request[i]);}
 DMX512_Service();assert(muted && !tx_state);discovery_cycle();
 printf("RDM control: late unicast changes mute without late ACK; invalid checksum never unmutes\n");
}
/* Nessun keepalive specifico del controller: pausa operatore, rinnovo e recovery. */
static void rdm_controller_hold_tests(void) {
 for(unsigned node=1;node<=2;node++) {
  time_us=1000000;advance_us(0);InitDMX512(&uart);RDM_Init();dmx_port_mode=node;DMX512_Service();
  wire_transact(0x0060,0x20,NULL,0);assert(rdm_controller_seen);
  advance_us(10000000);DMX512_Service();TIM7->SR|=TIM_SR_UIF;TIM7_IRQHandler();
  assert(!tx_state && !(coils&RDM_DIR_Pin));
  uint8_t a[2]={0,79};wire_transact(0x00F0,0x30,a,2);wire_transact(0x00F0,0x20,NULL,0);
  assert(Word(tx_data+24)==79);uint32_t stamp=rdm_controller_at;
  advance_us(29000000);DMX512_Service();TIM7->SR|=TIM_SR_UIF;TIM7_IRQHandler();assert(!tx_state);
  /* CRC errato non riapre i30 s; resta solo la guardia di attivita' RX. */
  unsigned n=build(0x0060,0x20,NULL,0,false);request[n-1]^=1;
  receive(USART_ISR_FE,0);for(unsigned i=0;i<n;i++){advance_us(44);receive(8,request[i]);}
  DMX512_Service();assert(!tx_state && rdm_controller_at==stamp);
  advance_us(1010000);DMX512_Service();line_high=0;
  TIM7->SR|=TIM_SR_UIF;TIM7_IRQHandler();assert(!tx_state && !rdm_controller_seen);
  line_high=1;registers.ISR=USART_ISR_BUSY;
  TIM7->SR|=TIM_SR_UIF;TIM7_IRQHandler();assert(!tx_state);
  registers.ISR=0;TIM7->SR|=TIM_SR_UIF;TIM7_IRQHandler();
  assert(tx_state==1);finish_tx();assert(tx_count==513);
  /* Richiesta a cavallo della scadenza: stato RX protetto, poi rinnovo. */
  wire_transact(0x0060,0x20,NULL,0);stamp=rdm_controller_at;
  advance_us((29999u-(tick-stamp))*1000u);
  n=build(0x0060,0x20,NULL,0,false);receive(USART_ISR_FE,0);
  advance_us(44);receive(8,request[0]);advance_us(44);receive(8,request[1]);
  advance_us(1500);TIM7->SR|=TIM_SR_UIF;TIM7_IRQHandler();
  assert(!tx_state && bus_state==BUS_RDM_RX);
  for(unsigned i=2;i<n;i++){advance_us(44);receive(8,request[i]);}
  DMX512_Service();assert(tx_state);finish_tx();assert(rdm_controller_seen && rdm_controller_at!=stamp);
  uint8_t role=0;wire_transact(PID_DMX_PORT_MODE,0x30,&role,1);DMX512_Service();assert(applied_port==0);
  role=node;wire_transact(PID_DMX_PORT_MODE,0x30,&role,1);DMX512_Service();
  assert(applied_port==node && rdm_controller_seen);
  advance_us(2100000);DMX512_Service();TIM7->SR|=TIM_SR_UIF;TIM7_IRQHandler();assert(!tx_state);
  /* Header incompleto o errore UART senza messaggio valido non rinnova. */
  InitDMX512(&uart);RDM_Init();dmx_port_mode=node;DMX512_Service();advance_us(2100000);
  receive(USART_ISR_FE,0);receive(8,0xCC);receive(8,1);
  TIM7->SR|=TIM_SR_UIF;TIM7_IRQHandler();assert(!tx_state && !rdm_controller_seen);
  receive(USART_ISR_ORE,0);advance_us(40000);DMX512_Service();TIM7->SR|=TIM_SR_UIF;TIM7_IRQHandler();
  assert(tx_state==1);finish_tx();
 }
 /* Scadenza monotona oltre il wrap di HAL_GetTick. */
 time_us=((uint64_t)UINT32_MAX-10000u)*1000u;advance_us(0);
 InitDMX512(&uart);RDM_Init();dmx_port_mode=1;DMX512_Service();wire_transact(0x0060,0x20,NULL,0);
 advance_us(15000000);DMX512_Service();TIM7->SR|=TIM_SR_UIF;TIM7_IRQHandler();assert(!tx_state && rdm_controller_seen);
 advance_us(15100000);DMX512_Service();TIM7->SR|=TIM_SR_UIF;TIM7_IRQHandler();assert(tx_state==1 && !rdm_controller_seen);finish_tx();
 puts("Node RDM hold30s: both Nodes, no keepalive, 10s pause + SET/GET, renewal, invalid CRC, expiry during RX, role change, UART recovery and tick wrap PASS");
}
int main(void) {
 memset(memory,255,sizeof memory);assert(EE_InitMemory()==HAL_OK && EE_LoadConfig()==HAL_OK);
 uint8_t eui[]={0,4,0xA3,1,2,3};memcpy(memory+0xFA,eui,6);RDM_Init();assert(RDM_Enabled());
 assert(uid[0]==0x17 && uid[1]==0xFA && uid[2]==0xA3 && uid[5]==3);
 InitDMX512(&uart);
 /* Risposte nella finestra valida, incluse le soglie che richiedevano
    TimerArm(1): nessun ARR nullo e RX ripristinata dopo TC. */
 uint8_t timer_probe[2]={0xFE,0xAA};unsigned delays[]={0,1,198,199,200,201,500,1790};
 for(unsigned discovery=0;discovery<2;discovery++)for(unsigned i=0;i<sizeof delays/sizeof delays[0];i++) {
  registers.ISR=0;uint32_t end=DMX512_Cycles();advance_us(delays[i]);
  assert(DMX512_SendPacket(timer_probe,2,discovery!=0,end));
  if(!TIM7->ARR)printf("RDM TIMER BLOCK: delay=%u discovery=%u tx=%u CR1=%lX DIER=%lX SR=%lX ARR=%lu\n",delays[i],discovery,tx_state,(unsigned long)TIM7->CR1,(unsigned long)TIM7->DIER,(unsigned long)TIM7->SR,(unsigned long)TIM7->ARR);
  assert(TIM7->ARR>=1);finish_tx();assert(!tx_state && !(coils&RDM_DIR_Pin) && (registers.CR1&USART_CR1_RE));
 }
 printf("RDM TIMER: 16 turnaround cases including 199/200 us complete and return RX\n");
 /* Richiesta NVIC spuria: non può anticipare turnaround/BREAK/MAB. */
 uint8_t probe[2]={0xFE,0xAA};assert(DMX512_SendPacket(probe,2,true,DMX512_Cycles()));
 assert((TIM7->CR1&TIM_CR1_URS) && timer_pending_clears);
 TIM7_IRQHandler();assert(tx_state==5 && TIM7->ARR==199);
 timer();assert(tx_state==3 && tx_index==1 && registers.TDR==0xFE);
 receive(USART_ISR_FE|USART_ISR_NE|USART_ISR_ORE,0);
 assert(!(registers.ISR&(USART_ISR_FE|USART_ISR_NE|USART_ISR_ORE)) && tx_state==3);
 finish_tx();assert(!TIM7->DIER && !(TIM7->CR1&TIM_CR1_CEN));
 TIM7->SR=TIM_SR_UIF;TIM7_IRQHandler();assert(!tx_state);TIM7->SR=0;
 for(unsigned b=0;b<3;b++){brand=b;transact(0x0081,0x20,NULL,0);assert(tx_data[23]==strlen(Brand_Current()->manufacturer) && !memcmp(tx_data+24,Brand_Current()->manufacturer,tx_data[23]));transact(0x0080,0x20,NULL,0);assert(!memcmp(tx_data+24,Brand_Current()->model,tx_data[23]));transact(0x0060,0x20,NULL,0);assert(Word(tx_data+26)==96u && tx_data[26]==0 && tx_data[27]==0x60);}brand=0;
 assert(ADSW_UPLOADER_PRODUCT_ID==96u);
 transact(0x0060,0x20,NULL,0);assert(tx_data[16]==0 && tx_data[23]==19 && Word(tx_data+26)==ADSW_RDM_MODEL_ID && Word(tx_data+34)==12);
 transact(0x0081,0x20,NULL,0);assert(tx_data[23]==strlen(Brand_Current()->manufacturer));
 uint8_t address[]={1,0xF0};transact(0x00F0,0x30,address,2);assert(dmx_address==496 && tx_data[16]==0);
 transact(0x00F0,0x20,NULL,0);assert(Word(tx_data+24)==496);
 address[0]=address[1]=0;transact(0x00F0,0x30,address,2);assert(tx_data[16]==2 && Word(tx_data+24)==6 && dmx_address==496);
 transact(0xFFFF,0x20,NULL,0);assert(tx_data[16]==2 && Word(tx_data+24)==0);
 transact(0x0060,0x30,NULL,0);assert(tx_data[16]==2 && Word(tx_data+24)==5);
 uint8_t identify_on=1;transact(0x1000,0x30,&identify_on,1);assert(identify);identify_on=0;transact(0x1000,0x30,&identify_on,1);assert(!identify);
 uint8_t label[]={'N','o','d','e'};transact(0x0082,0x30,label,4);transact(0x0082,0x20,NULL,0);assert(tx_data[23]==4 && memcmp(tx_data+24,label,4)==0);
 uint8_t range[12]={0};memset(range+6,255,6);unsigned n=build(1,0x10,range,12,true);
 RDM_Receive(request,n,DMX512_Cycles());assert(tx_state==5);finish_tx();assert(tx_count==24 && tx_data[7]==0xAA);
 n=build(2,0x10,NULL,0,false);RDM_Receive(request,n,DMX512_Cycles());finish_tx();assert(muted);
 n=build(1,0x10,range,12,true);RDM_Receive(request,n,DMX512_Cycles());assert(!tx_state);
 n=build(3,0x10,NULL,0,true);RDM_Receive(request,n,DMX512_Cycles());assert(!muted && !tx_state);
 for(unsigned pid=PID_DMX_PORT_MODE;pid<=PID_RELAY_OFF_TIME;pid++) {
  uint8_t p[2];PutWord(p,pid);transact(0x0051,0x20,p,2);assert(tx_data[16]==0 && Word(tx_data+24)==pid);
  transact(pid,0x20,NULL,0);assert(tx_data[16]==0);
  uint8_t value[2];unsigned size=tx_data[23];memcpy(value,tx_data+24,size);
  transact(pid,0x30,value,size);assert(tx_data[16]==0);
  memset(value,255,size);transact(pid,0x30,value,size);assert(tx_data[16]==2 && Word(tx_data+24)==6);

 }
 /* PDL errata, richiesta tardiva, sub-device e broadcast: nessuna modifica indebita. */
 unsigned bad=build(0x00F0,0x30,NULL,0,false);RDM_Receive(request,bad,DMX512_Cycles());finish_tx();assert(tx_data[16]==2 && Word(tx_data+24)==1);
 bad=build(0x00F0,0x30,address,2,false);uint32_t ended=DMX512_Cycles();advance_us(2001);RDM_Receive(request,bad,ended);assert(!tx_state && dmx_address==496);
 bad=build(0x0060,0x20,NULL,0,false);request[19]=1;PutWord(request+24,0);uint16_t sum=0;for(unsigned i=0;i<24;i++)sum+=request[i];PutWord(request+24,sum);
 RDM_Receive(request,bad,DMX512_Cycles());finish_tx();assert(tx_data[16]==2 && Word(tx_data+24)==9);
 bad=build(0x0060,0x20,NULL,0,true);RDM_Receive(request,bad,DMX512_Cycles());assert(!tx_state);
 transact(0x0709,0x20,NULL,0);assert(tx_data[16]==2 && Word(tx_data+24)==5);
 uint8_t invalid=3;transact(PID_DMX_PORT_MODE,0x30,&invalid,1);assert(tx_data[16]==2 && dmx_port_mode==0);
 uint8_t net[9]={0,0,0,1,192,168,4,20,24};uint32_t old_ip=ip_address;transact(0x0706,0x30,net,9);assert(tx_data[16]==0 && ip_address==old_ip);
 transact(0x0706,0x20,net,4);assert(memcmp(tx_data+28,net+4,5)==0 && ip_address==old_ip);
 transact(0x0709,0x30,net,4);assert(tx_data[16]==0 && (ip_address&255)==192 && net_mask==0x00FFFFFF);
 transact(0x0700,0x20,NULL,0);assert(Word(tx_data+28)==1);
 transact(0x0705,0x20,net,4);assert(tx_data[23]==10 && tx_data[33]==0);
 uint8_t dhcp_off[5]={0,0,0,1,0};assert(use_dhcp==0);transact(0x0703,0x30,dhcp_off,5);assert(use_dhcp==0);
 transact(0x0703,0x20,dhcp_off,4);assert(tx_data[28]==0);
 transact(0x0709,0x30,dhcp_off,4);assert(use_dhcp==0);
 uint32_t before_ip=ip_address;net[8]=33;transact(0x0706,0x30,net,9);assert(tx_data[16]==2 && ip_address==before_ip);
 uint8_t dns[5]={0,8,8,4,4};transact(0x070B,0x30,dns,5);transact(0x070B,0x20,dns,1);assert(tx_data[16]==0 && memcmp(tx_data+24,dns,5)==0);
 uint8_t role=1;transact(PID_DMX_PORT_MODE,0x30,&role,1);assert(dmx_port_mode==1);DMX512_Service();assert(applied_port==1);
 dmx_address=1;InitRelay();art_levels[0]=201;art_levels[511]=99;advance_us(30100000);DMX512_Service();timer();assert(tx_state==1 && (coils&RDM_DIR_Pin));
 RelayTask();assert(active_proto==1 && (relay_target_mask&1));
 finish_tx();assert(tx_data[0]==0 && tx_data[1]==201 && tx_data[512]==99 && tx_count==513);
 art_valid=false;DMX512_Service();advance_us(30000);timer();finish_tx();assert(tx_data[1]==0 && tx_data[512]==0);
 assert(CFG_SetValue(CFG_DMX_PORT_MODE,2));DMX512_Service();sac_levels[0]=45;advance_us(2100000);DMX512_Service();timer();finish_tx();assert(tx_data[1]==45);RelayTask();assert(active_proto==2 && !(relay_target_mask&1));
 /* Main fermo: scaduta la cache, TX continua ma soltanto con zeri. */
 advance_us(100000);timer();finish_tx();assert(tx_data[1]==0);
 /* Messaggio RDM completo ricevuto nella finestra Node: stesso proprietario UART. */
 n=build(0x0060,0x20,NULL,0,false);receive(USART_ISR_FE,0);
 for(unsigned i=0;i<n;i++){advance_us(44);receive(USART_ISR_RXNE_RXFNE,request[i]);}
 assert(rdm_ready);DMX512_Service();assert(tx_state);finish_tx();assert(tx_data[0]==0xCC && controller_seen);
 timer();assert(tx_state==0); /* Controller presente: niente contesa TX autonoma. */
 /* RX di un checksum errato non produce risposta. */
 n=build(0x0060,0x20,NULL,0,false);request[n-1]^=1;receive(USART_ISR_FE,0);
 for(unsigned i=0;i<n;i++){advance_us(44);receive(USART_ISR_RXNE_RXFNE,request[i]);}
 DMX512_Service();assert(!tx_state);
 /* Ritorno IN senza reset; dati completi, nessun echo del proprio TX. */
 assert(CFG_SetValue(CFG_DMX_PORT_MODE,0));DMX512_Service();assert(applied_port==0 && !(coils&RDM_DIR_Pin));
 receive(USART_ISR_FE,0);receive(8,0);receive(8,222);receive(8,12);receive(USART_ISR_FE,0);DMX512_Service();assert(dmxRxCount==2 && dmxRxBuffer[0]==222 && dmxRxBuffer[2]==0);
 advance_us(2100000);DMX512_Service();RDM_Task();assert(!RDM_SavePending());assert(EE_LoadConfig()==HAL_OK && dmx_address==1);
 /* Migrazione v2 -> v3: ignora il precedente byte 0x27, conserva identità e dmx_mode. */
 dmx_mode=3;assert(EE_SaveConfig()==HAL_OK);uint8_t saved[256];memcpy(saved,memory,256);saved[2]=2;saved[0x27]=0xB2;
 for(int cut=0;cut<30;cut++) {
  memcpy(memory,saved,256);fail_at=cut;io_count=0;(void)EE_LoadConfig();unsigned ops=io_count;fail_at=-1;
  assert(EE_LoadConfig()==HAL_OK && dmx_port_mode==0 && dmx_mode==3);
  for(unsigned i=0;i<128;i++)if(i!=2 && i!=0x27)assert(memory[i]==saved[i]);
  unsigned count=writes;assert(EE_LoadConfig()==HAL_OK && writes==count);if(ops<=(unsigned)cut)break;
 }
 assert(CFG_SetValue(CFG_DMX_PORT_MODE,2));assert(EE_SaveConfig()==HAL_OK);dmx_port_mode=0;assert(EE_LoadConfig()==HAL_OK && dmx_port_mode==2);
 memory[0x27]=0xB3;assert(EE_LoadConfig()==HAL_ERROR);memory[0x27]=0xB0;
 /* TX guasto non lascia il driver abilitato senza limite. */
 dmx_port_mode=1;DMX512_Service();advance_us(30100000);DMX512_Service();timer();timer();timer();assert(tx_state==3);
 timer();assert(tx_state==0 && !(coils&RDM_DIR_Pin) && tx_faults);

 /* GET/SET reali dal framing UART, consecutivi, in IN e in entrambi i Node. */
 for(unsigned mode=0;mode<3;mode++) {
  InitDMX512(&uart);assert(CFG_SetValue(CFG_DMX_PORT_MODE,mode));DMX512_Service();
  if(mode){advance_us(2100000);DMX512_Service();timer();finish_tx();}
  for(unsigned k=0;k<24;k++) {
   uint8_t a[2]={0,(uint8_t)(20+k)};bool setting=(k&1)==0;
   n=build(0x00F0,setting?0x30:0x20,setting?a:NULL,setting?2:0,false);
   advance_us(200);receive(USART_ISR_FE,0);assert(bus_state==BUS_START_CODE);
   if(mode && k==0){advance_us(40000);timer();assert(!tx_state && bus_state==BUS_START_CODE);}
   for(unsigned i=0;i<n;i++) {
    advance_us(44);receive(USART_ISR_RXNE_RXFNE,request[i]);
    if(mode && k==0 && i==0){timer();assert(!tx_state && bus_state==BUS_RDM_RX);}
   }
   assert(bus_state==BUS_RDM_PENDING && rdm_ready);
   if(mode){TIM7->ARR=499;timer();assert(!tx_state && bus_state==BUS_RDM_PENDING);}
   DMX512_Service();assert(tx_state && bus_state==BUS_RDM_REPLY);
   unsigned before_writes=writes;RDM_Task();assert(writes==before_writes);
   finish_tx();assert(bus_state==BUS_IDLE && !DMX512_TxBusy());
   assert(RDM_PacketValid(tx_data,tx_count) && tx_data[16]==0 && tx_data[20]==(setting?0x31:0x21));
   if(!setting)assert(Word(tx_data+24)==19+k); /* GET subito dopo il SET precedente. */
  }
  if(mode){advance_us(30100000);DMX512_Service();timer();assert(tx_state==1);finish_tx();assert(tx_count==513 && tx_data[0]==0);}
 }
 /* SET ruolo seguito dal GET prima del cambio hardware: il pacchetto non va scartato. */
 for(unsigned mode=0;mode<3;mode++) {
  uint8_t next_mode=mode;wire_transact(PID_DMX_PORT_MODE,0x30,&next_mode,1);assert(tx_data[16]==0);
  wire_transact(PID_DMX_PORT_MODE,0x20,NULL,0);assert(tx_data[16]==0 && tx_data[24]==mode);
  DMX512_Service();assert(applied_port==mode);
 }
 /* Recupero RX incompleto, lunghezza errata, checksum e errori UART, senza TX a metà. */
 receive(USART_ISR_FE,0);receive(USART_ISR_RXNE_RXFNE,0xCC);receive(USART_ISR_RXNE_RXFNE,1);
 assert(bus_state==BUS_RDM_RX);advance_us(2300);timer();assert(bus_state==BUS_IDLE && !tx_state);
 receive(USART_ISR_FE,0);receive(8,0xCC);receive(8,1);receive(8,1);assert(bus_state==BUS_IDLE);
 receive(USART_ISR_FE,0);receive(8,0xCC);receive(USART_ISR_ORE,0);assert(bus_state==BUS_IDLE && !tx_state);
 n=build(0x0060,0x20,NULL,0,false);receive(USART_ISR_FE,0);
 for(unsigned i=0;i<n;i++){advance_us(44);receive(8,request[i]);}
 assert(rdm_ready);advance_us(2100);timer();assert(rdm_ready && bus_state==BUS_IDLE);DMX512_Service();assert(!rdm_ready && !tx_state);
 /* Un nuovo BREAK dopo un pacchetto pendente non permette la vecchia risposta. */
 n=build(0x0060,0x20,NULL,0,false);receive(USART_ISR_FE,0);
 for(unsigned i=0;i<n;i++){advance_us(44);receive(8,request[i]);}
 receive(USART_ISR_FE,0);DMX512_Service();assert(!tx_state && bus_state==BUS_START_CODE);
 receive(USART_ISR_ORE,0);assert(bus_state==BUS_IDLE);
 /* I PID rete erano già annunciati: verifica l'elenco e i complementari. */
 transact(0x0050,0x20,NULL,0);
 for(unsigned pid=0x0700;pid<=0x070B;pid++)if(pid!=0x0704 && pid!=0x0707 && pid!=0x0708){bool found=false;for(unsigned i=0;i<tx_data[23];i+=2)if(Word(tx_data+24+i)==pid)found=true;assert(found);}
 uint8_t iface[4]={0,0,0,1};transact(0x0701,0x20,iface,4);assert(tx_data[23]==12);
 transact(0x0702,0x20,iface,4);assert(tx_data[23]==10 && memcmp(tx_data+28,gnetif.hwaddr,6)==0);
 uint8_t static2[9]={0,0,0,1,10,45,67,89,20};transact(0x0706,0x30,static2,9);
 uint32_t prior_ip=ip_address;n=build(0x0709,0x30,iface,4,false);RDM_Receive(request,n,DMX512_Cycles());assert(tx_state);
 RDM_Task();assert(ip_address==prior_ip && network_job.fields);finish_tx();assert(ip_address==prior_ip);
 /* Il GET immediato completa prima il lavoro ACK precedente, senza I2C. */
 transact(0x0706,0x20,iface,4);assert(memcmp(tx_data+28,static2+4,5)==0 && ip_address!=prior_ip && net_mask==lwip_htonl(0xFFFFF000u));
 uint8_t no_route[8]={0};transact(0x070A,0x30,no_route,8);transact(0x070A,0x20,NULL,0);assert(!memcmp(tx_data+24,no_route,8));
 no_route[3]=1;transact(0x070A,0x30,no_route,8);assert(tx_data[16]==2 && Word(tx_data+24)==0xB);
 uint8_t route[8]={0,0,0,0,10,45,64,1};uint32_t prior_gateway=gateway;
 n=build(0x070A,0x30,route,8,false);RDM_Receive(request,n,DMX512_Cycles());RDM_Task();assert(gateway==prior_gateway);finish_tx();
 transact(0x070A,0x20,NULL,0);assert(tx_data[23]==8 && Dword(tx_data+24)==1 && !memcmp(tx_data+28,route+4,4));
 for(unsigned index=0;index<2;index++){uint8_t server[5]={(uint8_t)index,9,9,9,(uint8_t)(9+index)};transact(0x070B,0x30,server,5);transact(0x070B,0x20,server,1);assert(!memcmp(tx_data+24,server,5));}
 /* Round-trip EEPROM della configurazione statica non predefinita. */
 advance_us(300000);RDM_Task();assert(!RDM_SavePending());
 uint32_t saved_ip=ip_address,saved_mask=net_mask,saved_gateway=gateway,saved_dns1=dns1,saved_dns2=dns2;
 ip_address=net_mask=gateway=dns1=dns2=0;assert(EE_LoadConfig()==HAL_OK && !use_dhcp && ip_address==saved_ip && net_mask==saved_mask && gateway==saved_gateway && dns1==saved_dns1 && dns2==saved_dns2);
 /* ACK abortito: nessuna modifica rete applicata usando il TC di un futuro DMX. */
 uint8_t dhcp_on[5]={0,0,0,1,1};transact(0x0703,0x30,dhcp_on,5);assert(use_dhcp==0);
 transact(0x0709,0x30,iface,4);assert(tx_data[16]==2 && Word(tx_data+24)==0xB && staged_dhcp);
 uint8_t clear_static[9]={0,0,0,1,0,0,0,0,0};transact(0x0706,0x30,clear_static,9);
 n=build(0x0709,0x30,iface,4,false);RDM_Receive(request,n,DMX512_Cycles());timer();timer();timer();assert(tx_state==3);timer();RDM_Task();assert(!tx_state && use_dhcp==0 && staged_dhcp && !network_job.fields);
 transact(0x0709,0x30,iface,4);assert(use_dhcp==1 && !staged_dhcp);
 uint8_t bad_iface[4]={0,0,0,2};transact(0x0705,0x20,bad_iface,4);assert(tx_data[16]==2 && Word(tx_data+24)==6);
 dhcp_on[4]=2;transact(0x0703,0x30,dhcp_on,5);assert(tx_data[16]==2 && Word(tx_data+24)==6);
 transact(0x0706,0x30,static2,8);assert(tx_data[16]==2 && Word(tx_data+24)==1);
 transact(0x0700,0x30,NULL,0);assert(tx_data[16]==2 && Word(tx_data+24)==5);
 advance_us(300000);RDM_Task();assert(!RDM_SavePending());
 uint32_t keep_ip=ip_address,keep_gateway=gateway,keep_dns1=dns1,keep_dns2=dns2,keep_mask=net_mask;
 assert(EE_LoadConfig()==HAL_OK && ip_address==keep_ip && gateway==keep_gateway && dns1==keep_dns1 && dns2==keep_dns2 && net_mask==keep_mask && use_dhcp==1);

 /* Node separato dal problema mute: nessuna ricezione mentre DE guida il frame. */
 for(unsigned node=1;node<=2;node++) {
  InitDMX512(&uart);RDM_Init();dmx_port_mode=node;DMX512_Service();advance_us(2100000);DMX512_Service();
  timer();timer();timer();assert(tx_state==3 && (coils&RDM_DIR_Pin));
  uint16_t old_address=dmx_address;uint8_t address_in_tx[2]={0,77};
  n=build(0x00F0,0x30,address_in_tx,2,false);receive(USART_ISR_FE,0);
  for(unsigned i=0;i<n;i++){advance_us(44);receive(8,request[i]);}
  assert(!rdm_ready && tx_state==3 && dmx_address==old_address);finish_tx();
  wire_transact(0x00F0,0x30,address_in_tx,2);assert(dmx_address==77 && bus_state==BUS_IDLE);
  wire_transact(0x00F0,0x20,NULL,0);assert(Word(tx_data+24)==77);
 }
 printf("RDM Node topology: requests during own TX ignored; GET/SET in RX complete at TC for both Nodes\n");
 /* Sessione coordinata: il Manager rinnova con GET standard ogni500 ms.
    Dieci minuti per ciascun Node, senza trasmissioni autonome nella sessione. */
 for(unsigned node=1;node<=2;node++) {
  InitDMX512(&uart);RDM_Init();dmx_port_mode=node;DMX512_Service();
  for(unsigned heartbeat=0;heartbeat<1200;heartbeat++) {
   advance_us(500000);wire_transact(0x0060,0x20,NULL,0);
   DMX512_Service();timer();assert(!tx_state && !(coils&RDM_DIR_Pin));
  }
  uint8_t session_address[2]={0,78};wire_transact(0x00F0,0x30,session_address,2);
  wire_transact(0x00F0,0x20,NULL,0);assert(Word(tx_data+24)==78);
  /* Chiusura/scollegamento del controller: scade il lease, riparte un frame intero. */
  advance_us(30100000);DMX512_Service();timer();assert(tx_state==1);finish_tx();
  assert(tx_count==513 && !tx_state);
  uint8_t input_role=0;wire_transact(PID_DMX_PORT_MODE,0x30,&input_role,1);DMX512_Service();
  assert(applied_port==0 && dmx_port_mode==0 && !(coils&RDM_DIR_Pin));
 }
 puts("Node management session: 10 minutes per Node with 500ms GET, SET/readback, timeout resumes full DMX frame, return IN OK");
 rdm_controller_hold_tests();
 rdm_long_run();
 update_entry_tests();
 /* Un EUI non nel dominio noto disabilita soltanto RDM, mai UID di fallback. */
 char phy[256];uint32_t saved_cr1=registers.CR1;unsigned saved_bus=bus_state;
 DMX512_FormatDiagnostics(phy,sizeof phy);assert(strstr(phy,"ms=") && strstr(phy,"cr1=") && registers.CR1==saved_cr1 && bus_state==saved_bus);
 char diagnostic[256];RDM_FormatDiagnostics(diagnostic,sizeof diagnostic);assert(strstr(diagnostic,"rdm=1 uid=17FA:A3010203"));
 memory[0xFA]=0xFF;RDM_Init();assert(!RDM_Enabled());RDM_FormatDiagnostics(diagnostic,sizeof diagnostic);assert(strstr(diagnostic,"rdm=0 uid=0000:00000000 rx=0 late=0"));return 0;
}
"""

def run_boot_tests(tmp):
    """Esegue il controllo reale di main.c: I/O fallito, magic e token MAC.
    longjmp ferma solo le attese infinite del firmware nel processo host.
    """
    common = COMMON.replace('typedef struct {unsigned dummy;} I2C_HandleTypeDef;',
                            'typedef struct {unsigned ISR,CR1;} BootI2CRegs; '
                            'typedef struct {unsigned ErrorCode,State,Lock; BootI2CRegs *Instance;} I2C_HandleTypeDef;')
    common = common.replace('static bool fail_read,fail_write;',
                            'static bool fail_read,fail_write; static HAL_StatusTypeDef boot_read_failure;')
    common = common.replace('if(fail_read || io_fail())return HAL_ERROR;',
                            'if(boot_read_failure)return boot_read_failure; if(fail_read || io_fail())return HAL_ERROR;')
    (tmp/'h_files.h').write_text(common)
    source = (ROOT/'Core/Src/main.c').read_text()
    diagnostic = source[source.index('/* Diagnostica boot:'):source.index('void hardware_check(void)')]
    unlock = source[source.index('/* ========== Unlock nuovo dispositivo'):source.index('void HAL_TIM_PeriodElapsedCallback')]
    mocks = r'''
#include <setjmp.h>
static jmp_buf boot_exit;
static unsigned factory_calls,boot_reads,wd_refreshes;
static int input_mode;
static char screen[40];
static struct {unsigned RSR;} boot_rcc={.RSR=0x10000000};
static struct {unsigned VTOR;} boot_scb={.VTOR=0x08000000};
static struct {unsigned IDR;} boot_gpio={.IDR=192};
#define RCC (&boot_rcc)
#define SCB (&boot_scb)
#define GPIOB (&boot_gpio)
static unsigned __get_MSP(void) {return 0x2407FF00;}
static unsigned __get_BASEPRI(void) {return 0;}
static unsigned __get_CONTROL(void) {return 0;}
static unsigned __get_IPSR(void) {return 0;}
static unsigned HAL_I2C_GetState(I2C_HandleTypeDef *h) {return h->State;}
static int hiwdg1;
static void HAL_IWDG_Refresh(int *h) {(void)h;wd_refreshes++;}
#if defined(ADSW_I2C_BOOT_RECOVERY)
static void I2C1_FormatBootClear(char *out, size_t capacity)
{
 snprintf(out,capacity," clear=scl-low in=0 out=0 clocks=0 i2crst=0\r\n");
}
#endif
static void LCD_Clear(void) {screen[0]=0;}
static void LCD_DrawText(const char *s,int a,int b,int c,int d,int e) {
 (void)a;(void)b;(void)c;(void)d;(void)e;snprintf(screen,sizeof screen,"%s",s);
}
static void HardFactoryReset(bool preserve) {assert(!preserve);factory_calls++;longjmp(boot_exit,2);}
int USB_ReadLineTimeout(char *out,size_t capacity,uint32_t timeout) {
 tick+=timeout;boot_reads++;
 if(input_mode==1 && boot_reads==1) {snprintf(out,capacity,"FGMFC0FE7164570");return strlen(out);}
 if(input_mode==2 && boot_reads==1) {snprintf(out,capacity,"FGMFC0FE7164571");return strlen(out);}
 if(input_mode==3 && boot_reads<=600) return 0;
 longjmp(boot_exit,1);
}
'''
    body = r'''
int main(void) {
 BootI2CRegs regs={.ISR=0x8000,.CR1=1};hi2c1.Instance=&regs;
 memset(memory,255,sizeof memory);assert(EE_InitMemory()==HAL_OK && EE_LoadConfig()==HAL_OK);
 const uint8_t eui[]={0xFC,0x0F,0xE7,0x16,0x45,0x70};memcpy(memory+0xFA,eui,6);
 uint8_t preserved[128];memcpy(preserved,memory,128);unsigned before=writes;
 Startup_RecordEntry();assert(startup_diag.reset==0x10000000 && startup_diag.vtor==0x08000000);
#if defined(ADSW_I2C_BOOT_RECOVERY)
 input_mode=1;
 if(setjmp(boot_exit)==0) {Startup_SimpleUnlock();assert(0);}
 assert(!strcmp(screen,"I2C bus error") && startup_diag.stage==5);
 assert(!startup_diag.magic_attempted && factory_calls==0);
 char blocked[320];Startup_FormatDiagnostics(blocked,sizeof blocked);
 assert(strstr(blocked,"rc=-1") && strstr(blocked,"ping=-1 clear=scl-low"));
 assert(writes==before && !memcmp(memory,preserved,128));
 startup_bus_ready=true;boot_reads=0;input_mode=0;
#endif
 assert(Startup_SimpleUnlock()==1 && startup_diag.stage==3 && factory_calls==0 && boot_reads==0);
 assert(writes==before && !memcmp(memory,preserved,128));
 for(int status=1;status<=3;status++) {
  boot_read_failure=status;screen[0]=0;boot_reads=0;input_mode=1;
  if(setjmp(boot_exit)==0) {Startup_SimpleUnlock();assert(0);}
  assert(!strcmp(screen,"EEPROM read error") && startup_diag.stage==5);
  assert(startup_diag.magic_status==status && factory_calls==0);
  char diag[320];Startup_FormatDiagnostics(diag,sizeof diag);
  assert(strstr(diag,"magic=----") && strstr(diag,"ISR=00008000") && strstr(diag,"lines=3 "));
  assert(strstr(diag,"rtc=0 rtcISR=00000000 rtcErr=0 rtcLines=0 ping=-1"));
  assert(writes==before && !memcmp(memory,preserved,128));
 }
 boot_read_failure=HAL_OK;memory[0]=memory[1]=0;memcpy(preserved,memory,128);
 boot_reads=0;input_mode=2;
 if(setjmp(boot_exit)==0) {Startup_SimpleUnlock();assert(0);}
 assert(!strcmp(screen,"Wait for boot") && startup_diag.stage==4 && factory_calls==0);
 boot_reads=0;input_mode=3;tick=0;
 if(setjmp(boot_exit)==0) {Startup_SimpleUnlock();assert(0);}
 assert(startup_diag.stage==6 && wd_refreshes>=600 && factory_calls==0);
 assert(writes==before && !memcmp(memory,preserved,128));
 boot_reads=0;input_mode=1;tick=0;
 int exit_code=setjmp(boot_exit);if(!exit_code) {Startup_SimpleUnlock();assert(0);}
 assert(exit_code==2 && factory_calls==1); /* Solo token FGM+MAC esatto, come prima. */
 assert(writes==before && !memcmp(memory,preserved,128));
 puts("BOOT_TEST: magic valido, tre errori HAL senza provisioning, token MAC/timeout invariati, EEPROM intatta");
 return 0;
}
'''
    harness = '#include "h_files.h"\n'+mocks
    harness += f'#include "{ROOT / "Core/Src/cfg_io.c"}"\n#include "{ROOT / "Core/Src/eeprom.c"}"\n'
    (tmp/'test-boot.c').write_text(harness+diagnostic+unlock+body)
    for optimization, flags in (('-O0', []), ('-Os', ['-DADSW_I2C_BOOT_RECOVERY'])):
        exe=tmp/'test-boot'
        subprocess.run([os.environ.get('CC','cc'),'-std=c11',optimization,*flags,'-fsanitize=address,undefined',
                        '-fno-sanitize-recover=all','-Werror=implicit-function-declaration',
                        '-I'+str(tmp),'-I'+str(ROOT/'Core/Inc'),str(tmp/'test-boot.c'),'-o',str(exe)],check=True)
        subprocess.run([str(exe)],check=True)


def run():
    with tempfile.TemporaryDirectory(prefix='adsw100-tests-') as folder:
        tmp = Path(folder)
        (tmp / 'h_files.h').write_text(COMMON)
        for name in ['stm32h7xx_hal.h', 'main.h', 'ethernetif.h', 'usb_device.h', 'usbd_cdc_if.h', 'usbd_cdc.h']:
            (tmp / name).write_text('')
        for name in ['udp.h', 'pbuf.h', 'netif.h', 'ip4_addr.h', 'ip_addr.h', 'igmp.h', 'dhcp.h']:
            (tmp / 'lwip').mkdir(exist_ok=True)
            (tmp / 'lwip' / name).write_text('')
        gpio = []
        for ch in range(1, 13):
            # Per i test basta osservare la prima uscita; le altre usano pin distinti.
            for state, bit in [('ON', 0), ('OFF', 1)]:
                gpio += [f'#define CH{ch:02}_{state}_GPIO_Port (&gpio)',
                         f'#define CH{ch:02}_{state}_Pin {1 << (bit if ch == 1 else 2 + ((ch-2) % 14))}u']
        (tmp / 'main.h').write_text('\n'.join(gpio))
        cases = [('ART_TEST', 'artnet.c', ART), ('SAC_TEST', 'sacn.c', SAC),
                 ('RELAY_TEST', 'relay_driver.c', RELAY), ('CFG_TEST', 'cfg_io.c', CFG),
                 ('DMX_TEST', 'dmx_512.c', DMX), ('EE_TEST', 'eeprom.c', EE),
                 ('BRAND_EE_TEST', 'eeprom.c', BRAND_EE), ('UI_TEST', 'eeprom.c', UI), ('CDC_TEST', 'usb_debug.c', CDC), ('NODE_RDM_TEST', 'dmx_512.c', NODE_RDM)]
        for define, filename, body in cases:
            harness = tmp / 'test.c'
            identity = f'#include "{ROOT / "Core/Src/cfg_io.c"}"\n' if filename in ('artnet.c', 'eeprom.c', 'usb_debug.c') or define == 'NODE_RDM_TEST' else ''
            ui = ui_functions() if define == 'UI_TEST' else ''
            if define == 'NODE_RDM_TEST':
                identity += f'#include "{ROOT / "Core/Src/eeprom.c"}"\n#include "{ROOT / "Core/Src/rdm.c"}"\n#include "{ROOT / "Core/Src/relay_driver.c"}"\n'
            if filename in ('dmx_512.c', 'usb_debug.c'):
                identity += '#include "update_service.h"\n'
                identity += ('static bool update_armed; static unsigned update_reset_calls;\n'
                             'bool UpdateService_PhysicalAccess(void) { return update_armed; }\n'
                             'void UpdateService_TryReset(void) { ++update_reset_calls; }\n')
            if filename == 'dmx_512.c':
                identity += 'void UpdateService_TryDmxReset(void) { ++update_reset_calls; }\n'
                if define != 'NODE_RDM_TEST':
                    identity += 'void Relay_HoldPulses(bool hold) {}\n'
                identity += ''.join(f'#include "{ROOT / "Core/Update" / module}.c"\n'
                                    for module in ('dmx_fw_protocol', 'image_validation', 'crc32'))
                identity += ('bool ImagePlatform_Read(uint32_t a, uint8_t *b, size_t n) { return false; }\n'
                             'bool ImagePlatform_ValidateVectors(uint32_t a, uint32_t b, uint32_t c, uint32_t d) { return false; }\n')
            if define == 'CDC_TEST':
                identity += ('bool UpdateService_Cdc(char *line, char *response, size_t capacity, bool *enter) '
                             '{ return false; }\n')
                identity += f'#include "{ROOT / "Core/Src/eeprom.c"}"\n' + CDC_MOCK
            harness.write_text(f'#define {define}\n#include "h_files.h"\n' + identity + f'#include "{ROOT / "Core/Src" / filename}"\n' + ui + body)
            exe = tmp / 'test'
            sanitize = ['-fsanitize=address,undefined', '-fno-sanitize-recover=all'] if define == 'NODE_RDM_TEST' else []
            subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-Werror=implicit-function-declaration', *sanitize,
                            '-I'+str(tmp), '-I'+str(ROOT/'Core/Inc'), str(harness), '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True)
            print(define + ': PASS')
        run_boot_tests(tmp)

def arm_build(output, defines=(), configuration="Debug"):
    """Build C/ASM completa con GCC ARM di CubeIDE, senza cambiare il progetto.
    Usa gli include Debug da .cproject e il linker ADSW100; non esegue flash.
    """
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    candidates = list(Path('/Applications/STM32CubeIDE.app').rglob('arm-none-eabi-gcc'))
    cc = os.environ.get('ARM_CC') or (str(candidates[0]) if candidates else None)
    if not cc:
        raise SystemExit('Impostare ARM_CC con il percorso arm-none-eabi-gcc')
    import xml.etree.ElementTree as ET
    cfg = next(c for c in ET.parse(ROOT/'.cproject').iter('configuration') if c.get('name') == configuration)
    compiler = next(t for t in cfg.iter('tool') if t.get('superClass','').endswith('tool.c.compiler'))
    includes = list(dict.fromkeys(v.get('value') for o in compiler.findall('option')
                                 if o.get('valueType') == 'includePath' for v in o.findall('listOptionValue')))
    symbols = [v.get('value') for o in compiler.findall('option') if o.get('valueType') == 'definedSymbols'
               for v in o.findall('listOptionValue')]
    optimization = '-Os' if configuration == 'Release' else '-O0'
    flags = ['-mcpu=cortex-m7', '-mthumb', '-mfpu=fpv5-d16', '-mfloat-abi=hard',
             '-std=gnu11', optimization, '-g3', '-ffunction-sections', '-fdata-sections', '-Wall']
    flags += ['-D'+symbol for symbol in symbols] + list(defines)
    flags += ['-I'+str(ROOT/p[3:]) for p in includes]
    (output/'build-flags.txt').write_text(configuration+'\n'+'\n'.join(flags)+'\n')
    sources = []
    for folder in ['Core', 'LWIP', 'USB_DEVICE', 'Middlewares', 'Drivers/STM32H7xx_HAL_Driver/Src']:
        sources += [p for p in (ROOT/folder).rglob('*.c') if 'template' not in p.name and 'Boot' not in p.parts and p.name != 'update_engine.c']
    sources += [p for p in (ROOT/'Core').rglob('*.s') if 'Boot' not in p.parts]
    def compile_one(item):
        index, source = item
        obj = output/f'{index}.o'
        result = subprocess.run([cc, *flags, '-c', str(source), '-o', str(obj)], capture_output=True, text=True)
        return obj, result
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(compile_one, enumerate(sources)))
    (output/'compile.log').write_text(''.join(p.stdout+p.stderr for _, p in results))
    failures = [p for _, p in results if p.returncode]
    if failures:
        raise SystemExit('Compilazione fallita: vedere '+str(output/'compile.log'))
    result = subprocess.run([cc, *flags[:4], '--specs=nano.specs', '--specs=nosys.specs',
                             '-T'+str(ROOT/'STM32H743VITX_FLASH.ld'),
                             '-Wl,--gc-sections,-Map='+str(output/'ADSW100.map'),
                             *[str(obj) for obj, _ in results], '-Wl,--start-group', '-lc', '-lm',
                             '-Wl,--end-group', '-o', str(output/'ADSW100.elf')], capture_output=True, text=True)
    (output/'link.log').write_text(result.stdout+result.stderr)
    if result.returncode:
        raise SystemExit('Link fallito: vedere '+str(output/'link.log'))
    # Controllo sul vettore realmente linkato, non solo sul testo del linker.
    import struct
    prefix = cc[:-3]
    subprocess.run([prefix+'objcopy','-O','binary','--only-section=.isr_vector',
                    str(output/'ADSW100.elf'),str(output/'vectors.bin')],check=True)
    initial_sp, reset = struct.unpack_from('<II',(output/'vectors.bin').read_bytes())
    assert initial_sp == 0x2407FFE0 and initial_sp % 8 == 0
    assert initial_sp < 0x24080000-16 and reset & 1
    symbols = subprocess.check_output([prefix+'nm',str(output/'ADSW100.elf')],text=True)
    named = {name:int(address,16) for address,kind,name in
             re.findall(r'^([0-9a-fA-F]+)\s+(\w)\s+(\S+)$',symbols,re.M)}
    assert initial_sp == named['_estack'] and reset == named['Reset_Handler'] | 1
    assert named['_end'] + named['_Min_Heap_Size'] + named['_Min_Stack_Size'] <= initial_sp
    (output/'vector-check.txt').write_text(f'MSP={initial_sp:08X} Reset_Handler={reset:08X}\nAN2606 ROM9.1: PASS\n')
    print(f'ARM {configuration}: PASS ({len(sources)} unità, ELF/map/log in {output})')


if __name__ == '__main__':
    if len(sys.argv) >= 3 and sys.argv[1] in ('--arm-build', '--arm-release'):
        assert all(flag.startswith('-D') for flag in sys.argv[3:])
        arm_build(sys.argv[2], sys.argv[3:], "Release" if sys.argv[1] == "--arm-release" else "Debug")
    else:
        run()
