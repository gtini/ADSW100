# ADSW100 · bootloader e aggiornamento firmware

Candidata di banco ADSW100. La versione dell’immagine proviene da `FW_VERSION` in `Core/Inc/defs.h`. Il proprietario dell’aggiornamento è il bootloader STM32H743. L’applicazione offre identificazione, diagnostica e ingresso in servizio. Il boot non dipende da EEPROM, RTC esterno, NFC, display, Ethernet, lwIP o configurazione persistente.

## Layout STM32H743VITx

| Regione | Inizio | Fine esclusiva | Dimensione e uso |
| --- | ---: | ---: | --- |
| Boot | `0x08000000` | `0x08020000` | 128 KiB, bank 1 settore 0 |
| Riserva | `0x08020000` | `0x08100000` | 896 KiB, bank 1 settori 1–7 |
| Applicazione | `0x08100000` | `0x08200000` | 1 MiB, bank 2 settori 0–7 |
| SDI1 | `0x08100000` | `0x08100040` | Descriptor a 64 byte |
| SDC1 | `0x08100040` | `0x08100060` | Slot da 32 byte. Campi nei primi 16 byte |
| Vettori e payload | `0x08100400` | `0x08200000` | VTOR allineato a 1024 byte. Capacità payload 1.047.552 byte |

Gli asset Web nel link Release occupano 304.184 byte (`index.html`, `app.js`, `http.js`, `style.css`, Bootstrap CSS). L’immagine applicativa occupa circa 452 KiB con gli asset. Il datasheet assegna 2 MiB al codice VIT6. La Flash ha due bank da 1 MiB, settori da 128 KiB e programmazione a flash word di 256 bit con ECC. Il boot controlla il registro della capacità e l’assenza di bank swap prima di leggere o scrivere l’applicazione. Le primitive di scrittura usano esclusivamente i registri del bank 2 e la geometria sopra. Gli option byte restano a carico della procedura di produzione. Controllare BOOT0, indirizzo di boot, SWAP_BANK, RDP e WRP prima di programmare. Un WRP attivo in bank 2 fa fallire l’aggiornamento. [STM32H743VIT6](https://estore.st.com/en/stm32h743vit6-cpn.html) · [RM0433](https://www.st.com/resource/en/reference_manual/rm0433-stm32h743-and-stm32h753-arm-cortex-m7-32bit-mcu.pdf)

Il boot esegue dalla bank 1 mentre programma la bank 2, con stack DTCM a `0x2001FFE0`, cache e MPU disabilitate nel percorso Flash e IRQ mascherati. L’app conserva stack AXI a `0x2407FFE0`, configurazione del clock a 480 MHz e sezioni DMA Ethernet. Il salto pulisce NVIC e SysTick, imposta VTOR e MSP e passa al Reset_Handler Thumb verificato. L’app regola VTOR anche prima di HAL_Init usando il simbolo dei vettori linkati, dopo aver registrato la diagnostica all’ingresso main.

La riserva da 896 KiB conterrebbe l’immagine attuale, ma ridurrebbe il limite rispetto alla partizione da 1 MiB. Un dual-slot eseguibile richiederebbe immagini linkate per indirizzi distinti o una rimappatura. È stato scelto l’aggiornamento diretto su un solo slot con recupero nel boot residente. Il settore del commit viene cancellato per primo. La programmazione del nuovo commit avviene solo dopo validazione completa del payload e readback. Un’interruzione può rendere necessaria una nuova installazione dell’app; il boot residente resta disponibile. Il caso ECC doppio durante una lettura puntuale di bank 2 è gestito sul solo accesso controllato. Il comportamento elettrico e il recupero da ECC reale richiedono un banco. [RM0433](https://www.st.com/resource/en/reference_manual/rm0433-stm32h743-and-stm32h753-arm-cortex-m7-32bit-mcu.pdf) · [AN5342](https://www.st.com/content/st_com/en/technical-documents/an5342--how-to-use-error-correction-code-ecc-management-for-internal-memories-protection-on-stm32-mcus-stmicroelectronics_asset/chunk-003-topic-an5342-test-ecc-flash.html)

## Identità, formati e riferimenti

- RDM e catalogo NFC usano Manufacturer `0x17FA` e Model `0x0060` in tutti i brand. L’UID RDM resta quello derivato dall’EUI fisico. USB usa il seriale hardware STM32. L’Uploader usa Product ID 32 bit `96`, assegnato il 15 novembre 2026, e Target ID `1`, confermato il 12 dicembre 2026.
- RSH7 `876b3fa`, ramo `origin/Uploading-firmware-da-DMX`, usa Product `0x52534837`, Target 1, app a `0x08040000` e programmazione H743 a 32 byte. Da RSH7 derivano trasporto USB H7, handoff BKP30/BKP31, criteri di separazione del boot e ricevitore RS485. Il pin PE14 di stato del riferimento corrisponde a CH01_ON su ADSW100. Il boot ADSW100 forza quel pin basso insieme agli altri comandi bobina, ferma il riarmo di RL_ENABLE e pone PD8 in RX.
- DRV_STG4 `a7f1f16` usa Product 94, Target 1, app a `0x08008000`, programmazione G474 a 8 byte e flag versione SDI1 `MMmmpp`. Sono riutilizzati motore, validatore, decoder DMX e SDU1. URC_100 `44b54ea` legge il flag dai descriptor e separa il catalogo dal BIN. Il parser URC01 precedente `72634b4` accetta solo flag zero e richiede il parser aggiornato.
- [ST2FW v4](ST2FW_V4.md) contiene identità, mappa Flash, profilo di trasporto, BIN fisico allineato e catalogo NFC opzionale. Il descriptor SDI1 e il commit SDC1 restano nel BIN. Header, BIN, catalogo e contenitore sono coperti dai rispettivi CRC. Il JSON `17FA:0060` rev. 1 viaggia nel contenitore e resta esterno al BIN.
- I CRC coprono corruzione e troncamento. DMX v1 indirizza il gruppo Product/Target e presuppone una linea riservata alla manutenzione da parte di tecnici autorizzati. La versione installata si legge sul dispositivo dopo il riavvio.

## Build Release e file da usare

**Build Release → `Release/ADSW100.factory.hex` → un solo download con STM32CubeProgrammer.**

In STM32CubeIDE selezionare **Release** ed eseguire **Build Project**. La build compila l’applicazione e richiama il build indipendente del boot. Verifica gli indirizzi di carico dei due ELF, finalizza SDI1/SDC1 e genera automaticamente gli artefatti. La Release rigenera il filesystem ROM quando cambiano gli asset Web e rifà il pacchetto quando cambia uno dei due ELF o un input di packaging. È richiesto Python 3 nel PATH della build.

Con il makefile Release già generato da CubeIDE e GNU Tools for STM32 nel PATH, la stessa build da terminale è:

```sh
make -C Release -j8
```

| File | Destinazione |
| --- | --- |
| **`Release/ADSW100.factory.hex`** | Unico input per prima programmazione o sostituzione di boot e app via STM32CubeProgrammer |
| `Release/ADSW100.boot.hex` | Diagnosi e recupero del solo boot |
| `Release/ADSW100.application.hex` | Recupero mirato dell’app con boot residente già verificato |
| `Release/ADSW100.st2fw` | Aggiornamento applicativo USB CDC o DMX. Comprende il catalogo NFC e lascia il boot in sede |
| `Release/ADSW100.application.bin` | Immagine canonica applicativa con descriptor, commit e padding |
| `Release/.boot/ADSW100.boot.elf`, `Release/ADSW100.elf` | Simboli separati per debug. Usare attach/symbol-only sulla build programmata con HEX |

Per compilare soltanto il boot è disponibile `make -f Core/Boot/Makefile -j8`. Gli eventuali `ADSW100.hex` e `ADSW100.bin` prodotti dai convertitori generici CubeIDE contengono il payload dell’ELF applicativo. Per la programmazione ordinaria, selezionare il file con il suffisso **`.factory.hex`**.

## Prima installazione e recupero

1. Mettere i carichi in sicurezza. I contatti bistabili possono mantenere lo stato fisico precedente durante il boot. Per migrare una scheda in servizio, registrare versione, brand, policy, EUI, configurazione e metadati NFC e conservare una copia dell’HEX o BIN storico approvato.
2. Scollegare DMX **prima** di entrare nel DFU ROM ST. Con BOOT premuto premere e rilasciare RESET, poi rilasciare BOOT. In CubeProgrammer selezionare il dispositivo DFU. In alternativa selezionare la sonda SWD per seriale e usare Connect Under Reset se serve. Verificare identità, option byte in lettura e VDD nominale 3,3 V. Se geometria, protezione o alimentazione divergono, fermarsi prima dell’erase.
3. In **Erasing & Programming** selezionare `Release/ADSW100.factory.hex`. Attivare **Verify after programming**, lasciare disattivato **Skip flash memory erase before programming** e premere **Start Programming** una volta. Usare l’erase dei settori interessati dal file. Per la build corrente sono bank 1 settore 0 e bank 2 settori da 0 a 3. Gli indirizzi provengono dall’HEX. Da CLI eseguire un solo `-w Release/ADSW100.factory.hex -v` dopo la connessione. [Programmazione e cancellazione](https://dev.st.com/stm32cube-docs/prog/2.24.0/en/docs/markup/CubeProg_UserManual/Memory_programming_and_erasing.html) · [Comandi STM32CubeProgrammer](https://dev.st.com/stm32cube-docs/prog/2.24.0/en/docs/markup/CubeProg_Command_Lines.html)
4. Con BOOT rilasciato eseguire un reset fisico. Verificare la CDC applicativa con `@1 device.info` e `boot?`. Valori attesi Product `00000060`, Target `00000001`, la versione dell’immagine selezionata, Manufacturer `17FA`, Model `0060` e VTOR `08100400`. Su una scheda già configurata confrontare configurazione, EUI e metadati NFC con la fotografia iniziale.

L’HEX dichiara due segmenti distinti, a `0x08000000` e `0x08100000`. I settori intermedi della bank 1 sono riservati e possono contenere dati di una versione storica. Il parser di CubeProgrammer 2.24.0 ha letto offline entrambi i segmenti byte per byte. L’erase e il download sono stati simulati su Flash vuota e occupata. La conferma con download e readback fisici fa parte del collaudo di banco. [Boot ROM AN2606](https://www.st.com/resource/en/application_note/an2606-stm32-microcontroller-system-memory-boot-mode-stmicroelectronics.pdf)

### Diagnosi e recupero mirato

- Per provare un boot senza app valida sul banco, usare `ADSW100.boot.hex` quando la bank 2 è già vuota o non valida. Uscire da DFU con reset fisico e BOOT rilasciato. Cercare `ADSW100 Bootloader` e controllare Product 96, Target 1, geometria e UID con `usb_update.py --list` e `--port <porta> --info`.
- Dopo un aggiornamento DMX interrotto, ritentare l’invio dello stesso ST2FW in una nuova sessione. Vedi la procedura di recupero DMX. Con app valida ma avvio bloccato tenere premuto l’encoder durante RESET e rilasciarlo alla comparsa della porta boot. Se occorre ripristinare solo l’app tramite DFU ROM o SWD, usare `ADSW100.application.hex`.
- Per ripristinare il firmware storico, rientrare nel DFU ROM con DMX scollegato o usare SWD e programmare il BIN/HEX storico alla sua base originale. Questo sovrascrive il settore del boot custom. Per reinstallare la versione corrente usare `ADSW100.factory.hex`.

## USB SDU1

Con firmware applicativo avviato, tenere premuto l’encoder e lanciare, con `pyserial` disponibile:

```sh
python3 tools/usb_update.py --app-port <porta-app> --enter-bootloader --image Release/ADSW100.st2fw
```

Se è già visibile la porta boot, usare `--port <porta-boot> --image Release/ADSW100.st2fw`. Il client accoppia il seriale USB app con il seriale boot `B` più UID STM32, verifica i dati HELLO e controlla la version ID applicativa dopo l’avvio. Rilasciare l’encoder alla comparsa della porta boot.

Frame SDU1 v1, header little-endian e CRC32, request ID correlato. `HELLO` annuncia geometria/UID, `BEGIN` valida SDI1 prima di cancellare, `WRITE` accetta 1–1024 byte all’offset richiesto. Un doppione identico viene confermato senza riprogrammare. `END` valida e commette, `REBOOT` attende lo svuotamento dell’ACK. `STATUS` e `ABORT` sono disponibili in boot. Timeout di frame 5 s e di sessione 30 s. La CLI ritenta BEGIN, WRITE ed END idempotenti in caso di ACK mancante. In caso di disconnessione o NACK ripartire da una sessione nuova. Bootloader e applicazione condividono la stessa coppia USB VID/PID precedente, con seriale e stringa prodotto distinti.

## DMX e URC01

**Firmware Builder → ST2FW v4 → URC01 → DMX → bootloader → aggiornamento → riavvio.** Copiare `ADSW100.st2fw` sotto `0:/firmware/` sulla microSD e avviare l’invio in URC01. ADSW100 riconosce i frame `0x91` con encoder rilasciato. L’ingresso applicativo richiede otto INITIATE consecutivi identici entro 400 ms tra frame. Controlla envelope `02 06 01`, protocollo, CRC16, Product `96`, Target `1`, sessione non zero, descriptor e dimensione. L’encoder con RESET resta disponibile per il recupero locale.

### Ruolo della porta per la programmazione

**Prima di aggiornare con URC01 attuale, impostare `Port Mode` su `IN` anche se l’ADSW100 opera normalmente come Art-Net Node o sACN Node.** `Port Mode` è il ruolo della RS485, distinto da `Source Mode`. Usare la configurazione ordinaria del dispositivo e annotare il ruolo iniziale. Dedicare il segmento all’invio da URC01. Dopo il riavvio e la verifica di versione e commit, ripristinare il ruolo iniziale. La procedura DMX non richiede Ethernet, encoder o conferme aggiuntive.

### Verifica delle finestre Node

Art-Net Node e sACN Node condividono lo stesso driver. Dopo il TC dell’ultimo slot USART1, ADSW100 abbassa DE su PD8 e riabilita la ricezione su PB15. TIM7 apre una finestra di almeno 4 ms, estesa a circa 20 ms ogni 32 completamenti. Se arriva un BREAK in RX, l’ISR riconosce FE con byte zero, riceve lo Start Code `0x91` e raccoglie gli 86 byte di INITIATE. Il controllo di attività, BUSY e stato del ricevitore impedisce di avviare un nuovo TX durante il frame, anche dopo la scadenza nominale. Il primo INITIATE valido rinnova la cessione a 400 ms. L’ottavo consecutivo della stessa sessione richiede il reset dopo la fine degli impulsi relè.

| Tempo nominale | Durata |
| --- | ---: |
| Frame di livelli del Node, BREAK 176 µs, MAB 16 µs e 513 slot da 44 µs | 22,764 ms |
| Finestra RX dopo TC, ordinaria / ogni 32 completamenti | 4 / 20 ms |
| DE alto su URC01 per un INITIATE, incluso pre-MARK 8 µs, BREAK 120 µs, MAB 16 µs e 87 slot | 3,972 ms |
| Intervallo richiesto da URC01 tra TC e prossimo INITIATE | almeno 100 ms, almeno 50 invii |

Nel modello nominale con passo di circa 104 ms fra INITIATE, la fase cambia a ogni ripetizione. Una scansione in passi di 1 µs sulle fasi del ciclo Node di 32 frame trova almeno un inizio in RX entro 20 tentativi. Il modello trascura gli effetti elettrici delle sovrapposizioni e la latenza software. Il Node ha DE alto per circa l’83,5% del ciclo nominale e URC01 avvia ogni invio senza ascoltare il bus. Un INITIATE può quindi coincidere con il TX del Node prima dell’aggancio. La possibilità di trovare una finestra non qualifica l’aggancio con entrambi i trasmettitori attivi. Sullo stesso segmento RS485 deve guidare un solo trasmettitore alla volta. [Guida RS-485 TI](https://www.ti.com/lit/an/slla272d/slla272d.pdf#page=2)

DMX v1 seleziona il gruppo Product/Target. Tutti gli ADSW100 con Product `96` e Target `1` sullo stesso ramo ricevono l’aggiornamento. Per aggiornare una sola unità, selezionare il suo ramo RS485. Il protocollo non contiene un UID del singolo esemplare.

### Boot, recupero e relè

Il boot usa USART1 PB15, 250 kbaud 8N2, con PD8 basso. Prima dell’erase controlla Product/Target, sessione, descriptor, dimensione e compatibilità della Flash. TRANSFER accetta blocchi ordinati, con duplicati identici idempotenti. FINALIZE verifica completezza, CRC16 del trasporto, CRC32 del payload, readback e vettori, poi scrive SDC1 per ultimo e riavvia. Dopo un blocco perso o un timeout, ripetere lo stesso invio da URC01 in una nuova sessione. Se il trasferimento non inizia e l’app precedente è valida, il boot torna all’app. Se l’app è invalida, resta in recovery e accetta un nuovo aggiornamento DMX. URC01 attesta il completamento dell’invio. Il commit e la versione si verificano sul destinatario.

A sequenza INITIATE completata, TIM6 conclude gli impulsi SET e RESET attivi e sospende l’avvio di nuovi impulsi fino al reset o alla scadenza della richiesta. A IRQ mascherati si ricontrollano impulsi, TX, salvataggi RDM e riserva I²C. Il boot impone bassi tutti i pin bobina e PE4/RL_ENABLE e alimenta IWDG1. I contatti bistabili mantengono lo stato fisico durante l’aggiornamento. Dopo il riavvio riprende la normale logica di comando dell’applicazione. L’aggiornamento non modifica EEPROM, EUI, brand o configurazione persistente.

La query CDC `@1 update.dmx_status` espone BREAK (`br`), Start Code update (`sc`), frame interrotti (`short`), INITIATE validi (`init`), rifiuti framing/CRC (`frm`), identità (`id`), descriptor (`sdi`) e richieste di reset (`reset`). I contatori sono esadecimali. `boot` conserva l’ultimo stato DMX nei registri di backup, con stato nei 4 bit più significativi, blocchi nei successivi 12, INITIATE nei successivi 8 e sessioni negli 8 bassi. Stati `1` ingresso boot, `2` ricezione, `3` commit, `5` rientro senza trasferimento, `6` sessione da ripetere.

## Collaudo fisico da eseguire

| Prova | Evidenza da raccogliere |
| --- | --- |
| Boot-only, USB e DMX | Avvio con bank 2 vuota, con applicazione corrotta, con I²C1 indisponibile. Enumerazione, HELLO, CRC e recupero in entrambe le modalità |
| Flash | Readback di banco e version ID. Reset/power-cut durante cancellazione, scrittura e commit. Iniezione ECC su scheda di prova e permanenza nel boot. Hash del settore boot invariato |
| Relè e watchdog | Oscilloscopio su PE4, `RELAY_EN` e coil SET/RESET, da app a boot e al ritorno. Controllare assenza di nuovi impulsi nel boot e rispetto della durata di un impulso già iniziato. Verificare IWDG e stato reale dei contatti separatamente |
| DMX IN con URC01 attuale | Verificare su linea dedicata, a encoder rilasciato, gli otto INITIATE validi, il reset, il commit, il readback e la versione. Iniettare INITIATE incompleti, prodotto/target errati e sessione zero. Interrompere il trasferimento e ritentare con lo stesso file. Verificare il gruppo con due ricevitori passivi o isolare il ramo per programmare una sola unità. Provare encoder + RESET per recovery USB |
| Finestre Node | Misurare separatamente TXD e DE del Node e di URC01 con lo stesso riferimento temporale, senza collegare due uscite attive. Misurare TC → DE basso, i 4/20 ms e l’allineamento degli INITIATE variando la fase iniziale. Per verificare la ricezione a fine finestra usare un trasmettitore da banco sincronizzato con DE del Node. Osservare la prosecuzione in RX, la ripresa del TX dopo sequenza incompleta e la transizione al boot dopo otto INITIATE validi |
| USB | Interlock, seriale correlato, perdita/re-enumerazione, ritrasmissioni e riconnessione su host. Verificare anche la porta Boot dopo interruzione |
| Avvio caldo e I²C | Paragonare power-cycle, NRST, DFU ROM e reset SDU1; leggere `boot?`, `ee?`, `i2c?` e `nfc?`. Tenere separate le build sperimentali con bus clear e quelle normali. Confrontare i 128 byte EEPROM, EUI e metadati NFC prima e dopo |

Il blocco I²C applicativo investigato dopo DFU ROM rimane una verifica separata. Il recupero tramite il boot residente ha un percorso indipendente, con l’encoder durante RESET anche se l’applicazione è valida e il suo avvio si ferma.

## Matrice CDC

Il formato Workbench usa `@<id> <comando> [chiave=valore]` e risposte `@<id> OK …` o `@<id> ERR code=…`. Limite 256 byte per riga. I comandi storici continuano ad accettare CR/LF e a produrre le risposte già usate da console e provisioning. Le query applicative nominate nella tabella usano gli snapshot RAM già esposti da firmware, salvo le letture di fabbrica esistenti.

| ADSW100 | DRV_STG4 `a7f1f16` | RSH7 `876b3fa` | Argomenti e risposta ADSW100 | Disponibilità e accesso |
| --- | --- | --- | --- | --- |
| `device.info` | `device.info` | Identità di prodotto in SDU1 HELLO | Nessuno. Protocollo, Product, Target, versione, Manufacturer, Model | App, lettura |
| `device.identity` | `device.identity` | `rdm-state?` | Nessuno. UID e validità | App, lettura |
| `device.capabilities`, `help` | `device.capabilities`, `help` | Dispatcher a comandi testuali | `page=N`. Nome, argomento e accesso di una capability per pagina | App, lettura |
| `system.status` e `boot?` | `system.status` | `reset-cause?` | Uptime e comando RL_ENABLE. `boot?` mantiene reset, VTOR, MSP e diagnostica avvio | App, lettura. `boot?` anche durante l’attesa di provisioning |
| `hw.status` | `hw.status` | `eth?` per diagnostica PHY | MCU, capacità Flash, Device ID e revisione silicio | App, lettura |
| `update.dmx_status` | — | — | Contatori di ricezione e ultimo stato boot DMX | App, lettura |
| `update.status` | `update.status` | SDU1 STATUS per stato trasferimento | Disponibilità, interlock, marker, ABI boot e trasporto | App, lettura |
| `update.enter` | `update.enter version=<hex8>` | `fw update`, `bootloader` | `version=<hex8>` in formato MMmmpp. `OK state=queued transport=SDU1`, oppure errore | App, pressione fisica dell’encoder. Il reset attende ACK e fine TX/impulsi |
| `i2c?`, `nfc_i2c?` | `nfc.status`, diagnostica bus per periferica | Diagnostiche specifiche | Nessuno. Snapshot del bus live e ultimo errore | App, lettura. `i2c?` anche durante l’attesa di provisioning |
| `ee?`, `nfc?` | `eeprom.status`, `eeprom.detail`, `nfc.status` | Provisioning EEPROM specifico | Nessuno. Ultime operazioni EEPROM, stato NFC, errori e revisione | App, lettura. `ee?` anche durante l’attesa di provisioning |
| `nfc=0`, `nfc=1` | `nfc.pause enabled=<0 o 1>` | — | Abilitazione volatile, `OK VOLATILE CHECK i2c?` | App, servizio CDC legacy |
| `rdm.status`, `rdm?`, `rdm_phy?` | Analoga diagnostica per DMX e illuminazione | `rdm-state?`, `rdm-inline?`, `art-rdm?` | Nessuno. Snapshot responder e PHY, direzione, ricezione, contatori e timer | App, lettura |
| `ethernet.status`, `web?` | — | `eth?` | Nessuno. Stato link valido per porta e stack, stato Web legacy | App, lettura. `web?` anche durante l’attesa di provisioning |
| `lighting.status` | `lighting.status`, `dmx.tx` | — | Nessuno. Maschera relè comandata, ingressi, modalità manuale e ruolo porta | App, lettura |
| `brand?`, `menu_code?` | Identità e factory status specifici | `brand?` | Nessuno. Valore persistente o errore I/O | App, CDC legacy |
| `brand=<id>`, `menu_code=<0 o 1>` | `factory.provision` specifico DRV | `brand=<id>` e sblocco EEPROM RSH7 | Valori e policy esistenti. `OK REBOOT`, `LOCKED` o errore | App, provisioning CDC nei primi 30 s |
| SDU1 HELLO e STATUS | SDU1 HELLO e STATUS | SDU1 HELLO e STATUS | Nessun argomento. Info a 64 byte e stato a 28 byte | Boot, binario |
| SDU1 BEGIN, WRITE, END, ABORT, REBOOT | SDU1 v1 | SDU1 v1 | Descriptor, offset e dati, poi verifica, commit e riavvio | Boot, binario, sessione di aggiornamento |

Le operazioni I²C/EEPROM/NFC legacy restano disponibili tramite console. Un eventuale profilo Workbench può introdurre pagine strutturate aggiuntive dopo la validazione della semantica dei singoli campi.

## Provenienza e limiti di verifica

I sorgenti di protocollo e motore sotto `Core/Update` derivano da DRV_STG4 `a7f1f16`. La porta USB H743 e il marker BKP30/BKP31 derivano da RSH7 `8d25e6c`, con confronto sul ramo `876b3fa`. Gli stack ST provengono dal repository ADSW100 e sono compilati senza modifiche in un ELF separato. Gli script Python riprendono il codec ST2FW e il client SDU1 di DRV_STG4. La cronologia precedente della fase bootloader è documentata nell’audit. Il flusso corrente usa parser e generatori ST2FW v4 nelle directory ufficiali.
