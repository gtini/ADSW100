# Audit STM32CubeMX di ADSW100

## Perimetro e metodo

Confronto del worktree con `8153f6c` e con le baseline `7cbf16e` (1.4.0), `0b5fa6c` (rigenerazione a 480 MHz), `1e71467` (branding, prima degli interventi NFC/RDM), `d47b75e` (NFC) e `008ea92` (prima del Web). Per il middleware HTTP è stato esaminato anche il commit di integrazione `b732b7f`.

Esaminati 35 file C/H con marcatori `USER CODE` in `Core`, `LWIP` e `USB_DEVICE`. Le differenze sono state confrontate riga per riga con i marcatori di entrambe le revisioni. Controllati separatamente startup, `system_stm32h7xx.c`, `syscalls.c`, `sysmem.c`, linker, configurazioni di build e middleware. Riscontro con `ADSW100.ioc` e con i template locali `ethernetif_h7.ftl`, `lwip_c.ftl` e `eth_custom_phy_interface_{c,h}.ftl`. Il progetto indica CubeMX 6.18.1, DB.6.0.181 e STM32CubeH7 1.13.0.

## Sorgenti gestiti da CubeMX

**Nessuna modifica applicativa fuori da `USER CODE` rilevata nei sorgenti e header generati dopo la baseline a 480 MHz.** Il worktree di questo intervento non modifica quei file. Lo startup `Core/Startup/startup_stm32h743vitx.s` e i tre sorgenti di supporto senza marcatori sono invariati rispetto a `7cbf16e`.

| File o gruppo | Collocazione e origine |
| --- | --- |
| `Core/Src/main.c` | Include, funzioni di supporto, avvio e servizi DMX/RDM/NFC/Web in `Includes`, `0`, `1`, `2` e `WHILE`. Cambi al clock e all'ordine generato di `MX_LWIP_Init()` da `0b5fa6c`, coerenti con il `.ioc`. |
| `Core/Src/gpio.c`, `Core/Inc/gpio.h` | `GPIO_DigitalInputsInit()` e letture in `2`, dichiarazioni in `Prototypes`. |
| `Core/Src/i2c.c`, `Core/Src/stm32h7xx_it.c` | IRQ I2C1 in `I2C1_MspInit 0/1`, `I2C1_Init 2` e `I2C1_MspDeInit 1`, handler in `1` di `stm32h7xx_it.c`. Fuori dai marcatori, il confronto con la 1.4.0 evidenzia il timing generato e l'aggiornamento del commento dell'interrupt USB. |
| `LWIP/Target/ethernetif.c`, `Core/Src/stm32h7xx_hal_msp.c` | PHY in `low_level_init Code 1 for User BSP`, MAC in `MACADDRESS`. `HAL_ETH_MspInit/DeInit` e relativi include in `1` e `Includes` del file MSP. Entrambi i file invariati da `0b5fa6c`. Il template H7 riscontra i nomi delle sezioni DMA, i guard ARMCC e i rami con e senza BSP standard. |
| `LWIP/App/lwip.c`, `LWIP/Target/lwipopts.h` | Guard ARMCC riscontrati nel template. lwIP 2.2.1 e `LWIP_NETIF_STATUS_CALLBACK=1` dalla rigenerazione a 480 MHz. Opzioni HTTPD, POST, file custom e limiti HTTP in `USER CODE 1`. |
| `LWIP/Target/eth_custom_phy_interface.c/.h` | Scheletri invariati dalla 1.4.0. La chiamata `LAN9303_Init()` è in `PHY_INIT_0` del sorgente. Il marcatore `BEGIN Header` senza chiusura nei due file è presente anche nei template. |
| `Core/Src/tim.c`, `USB_DEVICE/Target/usbd_conf.c`, `USB_DEVICE/App/usbd_desc.h` | Prescaler TIM6 e sorgente USB ricondotti al `.ioc` della baseline 480 MHz. In `usbd_desc.h` è cambiato il commento sul seriale USB. |

I moduli applicativi indipendenti comprendono `web_server.c`, `nfc_i2c.c`, `rdm.c`, `dmx_512.c`, `relay_driver.c`, `network.c`, `LAN9303.c`, `cfg_io.c` ed `eeprom.c`. Lo script `WebUI/generate_fsdata.py` produce `fsdata.inc` dagli asset web.

## Coerenza con `ADSW100.ioc`

| Area | Riscontro e condizioni da preservare |
| --- | --- |
| Clock e timer | HSE 25 MHz, PLL1 M=5, N=192, P=2, Q=15, core 480 MHz, AHB 240 MHz, APB 120 MHz e USB HSI48. Generato con VOS0 e `FLASH_LATENCY_4`. TIM6 con clock 240 MHz, PSC=239 e ARR=999 mantiene 1 ms per i relè. |
| I2C1 e NFC | PB6/PB7 e timing `0x307075B1` coerenti. Il `.ioc` lascia disabilitati gli IRQ I2C1. I blocchi applicativi li mantengono mascherati durante MSP/HAL e li abilitano con priorità 2 dopo configurazione dei filtri. Abilitarli nel generatore rischia di anticipare gli IRQ o duplicare gli handler. |
| DMX/RDM | USART1 PB14/PB15 a 250 kbit/s, 8N2, con PD8 per la direzione. TIM7, interrupt e sequenza BREAK/MAB appartengono a `dmx_512.c`. L'handler applicativo risolve il vettore debole dello startup. |
| Ethernet e DMA | RMII, IRQ ETH a priorità 0 e PHY custom coerenti con il `.ioc`. L'MSP protetto conserva pin e clock. La mappa Release colloca descrittori e pool RX in RAM D2. `LWIP_RAM_HEAP_POINTER` vale `0x30006000`. Per riprodurre il layout servono anche il linker e i blocchi indicati nel rapporto. |
| MPU/cache | Il `.ioc` riporta cache disabilitate e regione D2 da 512 KiB. In esecuzione `main.c::MPU_Config()` imposta D1 da 512 KiB cacheabile, D2 da 256 KiB e D3 da 64 KiB non cacheabili in `USER CODE 0`. Le cache I/D si attivano prima di `HAL_Init()` in `USER CODE 1`. Controllare che una rigenerazione preservi l'ordine e mantenga un solo punto di inizializzazione. |
| Ingressi digitali | Il `.ioc` assegna PE5/PE6/PE7 a IN_01/IN_02/IN_03 in modalità EXTI e omette PE8. Il percorso effettivo è PE5/PE6/PE8/PE7, attivo basso, con PE8 configurato in `GPIO_DigitalInputsInit()`. Per allineare il `.ioc` occorre assegnare PE8 a IN_03, rinominare PE7 IN_04, verificare modo elettrico, pull e IRQ, quindi provare i quattro ingressi fisici prima di rimuovere eventuali duplicati. |

## Modifiche manuali prive di protezione del generatore

| File e punto | Modifica e origine | Rischio e soluzione proposta |
| --- | --- | --- |
| `STM32H743VITX_FLASH.ld`, `_estack`, sezioni ETH e `.noinit` | Linker di origine CubeMX usato in Debug e Release, senza marcatori `USER CODE`. Sezioni Ethernet in D2 e `.noinit` in D3 già nella 1.4.0, alias dei nomi DMA in `0b5fa6c` e margine stack di 32 byte per ROM DFU da `d47b75e`. | Una sostituzione può spostare i buffer DMA e perdere layout e margine DFU. In una copia isolata fissare lo script ADSW100 come linker applicativo `-T` per entrambe le configurazioni, con percorso distinto dal file emesso da CubeMX. Confrontare vettore iniziale, `_estack=0x2407ffe0`, descrittori e pool D2, heap e `.noinit` D3. |
| `Middlewares/Third_Party/LwIP/src/apps/http/httpd.c`, `HTTP_IS_DATA_VOLATILE`, `http_state_free()`, `http_post_request()`, `httpd_adsw_reply()` e ricezione | Patch locale da `b732b7f` per proprietà dei buffer custom, chiusura, framing POST e conferma HTTP differita. Il middleware vendor non ha zone di mantenimento personalizzate. `fs.c` e `httpd_structs.h` coincidono con i file del pacchetto 1.13.0. | Con `LibraryCopy=1` e `DeletePrevious=true` la copia del pacchetto può sostituire la patch o perdere `fsdata.inc`. Fissare versione e modalità di importazione, conservare e verificare separatamente la patch HTTP contro il pacchetto e ricreare `fsdata.inc` con lo script del repository. Eseguire la suite HTTP prima di recepire il risultato. |
| `.cproject`, configurazione Release | L'opzione CubeIDE `convertbinary=true` è stata aggiunta in `3ba0f5f`. È un'impostazione della build, priva di marcatori `USER CODE`. | Se il progetto CubeIDE viene ricreato, verificare nelle impostazioni di output che Release produca ancora il file BIN. |

Il C applicativo nei sorgenti generati era già protetto e non ha richiesto spostamenti. Le configurazioni attuali di linker, middleware C e `.ioc` sono state preservate. Una futura prova di generazione va eseguita in una copia isolata, con `KeepUserCode=true`, versione e pacchetto fissati e confronto dell'intero output. Prima del rilascio verificare su banco avvio, rete/DMA, DFU, convivenza I²C/NFC, ingressi e temporizzazioni DMX/RDM. L'audit di questo intervento è statico, con riscontro della build, senza rigenerazione o misure fisiche.

## Verifiche eseguite

- Build ARM Release riuscita. Mappa con `_estack=0x2407ffe0`, descrittori RX/TX a `0x30000000` e `0x30000060`, pool RX a `0x300000c0`, sezione `.noinit` assegnata a D3.
- Test host HTTP, Ethernet/diagnostica, NFC/EEPROM, DMX/RDM e stabilizzazione superati. Il linker host macOS ha segnalato la riduzione dell'allineamento di `__DATA,__common` durante il test HTTP.
- Otto test JavaScript superati e filesystem web ROM verificato. Browser con API simulate, 20 transizioni fra le cinque pagine nei due temi con mouse e tastiera e 32 combinazioni Monitor (12/512 slot, Levels/Numeric, Dark/Light, larghezze 320/390/768/1440 px).
