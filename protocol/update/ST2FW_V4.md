# Studio Due ST2FW · specifica v4

ST2FW descrive un'immagine applicativa canonica, la memoria di destinazione e il trasporto. Un Uploader sceglie l'algoritmo in base a famiglia di protocollo e MCU, poi usa Product e Target per indirizzare il destinatario. Il profilo dispositivo è un dato del Builder. URC01 non consulta il Device Catalog durante il trasferimento. ST2 legacy resta un percorso distinto.

## Struttura binaria

Interi senza segno little-endian. Gli intervalli sono semiaperti e tutti gli offset dei file sono assoluti. Il file è `header || BIN || JSON opzionale || CRC32C`. L'header comprende prefisso, mappa Flash e CRC. I record dell'header sono in ordine di indirizzo. I campi riservati valgono zero.

| Offset | Byte | Campo |
| ---: | ---: | --- |
| 0 | 4 | Magic ASCII `ST2F` |
| 4 | 2 | Versione del contenitore, 4 |
| 6 | 2 | Lunghezza header H, `144 + 16 × N + 4` |
| 8 | 4 | Product ID |
| 12 | 4 | Target ID. Con DMX v1, 1..255 |
| 16 | 4 | Firmware version ID identico a SDI1 |
| 20 | 4 | Offset BIN, uguale a H |
| 24 | 4 | Dimensione fisica BIN, incluso padding fino a program unit |
| 28 | 4 | CRC32 del BIN fisico |
| 32 | 4 | Offset JSON NFC, `H + dimensione fisica` |
| 36 | 4 | Lunghezza JSON NFC, al massimo 65536 byte |
| 40 | 4 | CRC32 JSON NFC |
| 44 | 2 | Manufacturer del prodotto, 1..65534 |
| 46 | 2 | Model ID del prodotto nel namespace Manufacturer |
| 48 | 4 | Revisione catalogo NFC |
| 52 | 32 | Etichetta modello UTF-8, 1..31 byte, terminatore e riempimento NUL |
| 84 | 4 | Base della Flash descritta |
| 88 | 4 | Capacità Flash attesa in byte |
| 92 | 4 | Inizio partizione applicativa |
| 96 | 4 | Fine esclusiva partizione applicativa |
| 100 | 4 | Dimensione logica immagine, prima del padding finale |
| 104 | 4 | Versione minima bootloader, nel namespace del target |
| 108 | 4 | Capability richieste. Bit 0 = motore SDI con offset, duplicati e commit verificato |
| 112 | 2 | Vendor MCU, 1 = STMicroelectronics |
| 114 | 2 | Famiglia MCU, 1 = H743, 2 = G474 |
| 116 | 2 | DBGMCU Device ID, tipo di silicio. L'UID individuale è distinto |
| 118 | 2 | Granularità e allineamento programmazione in byte |
| 120 | 2 | Famiglia protocollo, 1 = trasporti Studio Due per immagini SDI |
| 122 | 2 | Versione protocollo, 1 |
| 124 | 2 | Trasporti, bit 0 DMX, bit 1 USB SDU1, bit 2 staging locale |
| 126 | 2 | Massimo blocco DMX in byte |
| 128 | 2 | Gap DMX minimo dopo TX-complete in ms |
| 130 | 2 | Attesa minima prima del primo blocco dopo la finestra INITIATE, in ms |
| 132 | 2 | N, numero di record Flash, 2..16 |
| 134 | 2 | Riservato per evoluzione |
| 136 | 4 | Maschera delle bank di destinazione, bit `bank - 1` |
| 140 | 4 | Riservato per estensioni, inclusi vincoli di revisione hardware |
| 144 | 16 × N | Record Flash |
| H − 4 | 4 | CRC32 header, da 0 escluso il CRC stesso |
| H | Dimensione fisica | BIN applicativo con SDI1, SDC1, vettori, payload, padding FF |
| H + dimensione fisica | Lunghezza catalogo | JSON NFC opzionale |
| File size − 4 | 4 | CRC32C di tutti i byte precedenti, incluso CRC dell'header |

I campi NFC a offset 32, 36, 40 e 48 sono zero senza JSON. I campi Manufacturer e Model identificano il profilo indipendentemente dal JSON. Se presente, l'export verifica che il JSON dichiari la stessa coppia e una revisione positiva. L'Uploader verifica CRC e limiti del JSON senza interpretarne il contenuto. Massimi correnti H = 404 byte, BIN = 2 MiB, file = 2.163.096 byte.

Il CRC finale usa CRC-32C/Castagnoli, polinomio riflesso `82F63B78`, inizializzazione e XOR finale `FFFFFFFF`, test `123456789` = `E3069283`. I CRC interni usano ISO-HDLC. Il catalogo cloud continua a usare ISO-HDLC sull'intero file, incluso il CRC32C finale, così il checksum di trasporto distingue anche pacchetti validi della stessa lunghezza.

### Record Flash

| Offset record | Byte | Campo |
| ---: | ---: | --- |
| 0 | 4 | Offset dalla base Flash |
| 4 | 4 | Dimensione unità erase in byte |
| 8 | 4 | Numero unità consecutive |
| 12 | 2 | Numero bank a partire da 1 |
| 14 | 2 | Tipo. 1 boot protetto, 2 applicazione, 3 riservato |

I record coprono esaustivamente la Flash e non possono attraversare bank, sovrapporsi o avere buchi. La dimensione delle unità è per record, quindi la rappresentazione ammette geometrie non uniformi quando una famiglia supportata le autorizza. I record di tipo 2 coincidono esattamente con l'intervallo applicativo. Il primo record protegge l'inizio Flash. Un pacchetto non fornisce codice, indirizzi di registri o primitive Flash da eseguire.

I validatori correnti supportano H743 Device ID `0x450`, Flash 2048 KiB, due bank da 1024 KiB, settori da 128 KiB, flash word da 32 byte. G474 Device ID `0x469` supporta 512 KiB dual-bank (256 KiB per bank) e 256 KiB con un'unica bank descritta, page da 2 KiB e double word da 8 byte. Varianti diverse richiedono un profilo MCU di validazione supportato. [RM0433](https://www.st.com/resource/en/reference_manual/rm0433-stm32h743-and-stm32h753-arm-cortex-m7-32bit-mcu.pdf) · [RM0440](https://www.st.com/resource/en/reference_manual/dm00355726-stm32g4-series-reference-manual-stmicroelectronics.pdf)

### BIN SDI1 e SDC1

SDI1 resta formato 1 di 64 byte. Da offset 0: ASCII `SDI1`, versione u16 a 4, dimensione u16 a 6, Product u32 a 8, Target a 12, link address a 16, vector offset a 20, payload size a 24, firmware version a 28, CRC32 payload a 32, version flags a 36, commit offset a 40, commit slot size a 44, FF a 48..59, CRC32 dei primi 60 byte a 60. Il flag 0 conserva la codifica del target, il bit 0 dichiara `00MMmmpp`. Gli altri bit sono riservati. Offset vettori allineato a 1024, commit allineato alla program unit, dimensione commit compresa fra 16 e 32 byte e multipla della program unit. L'header e SDI1 devono concordare su identità, versione, indirizzo e lunghezza logica.

I primi 16 byte dello slot SDC1 contengono magic ASCII `SDC1`, CRC32 descriptor, CRC32 payload e lunghezza logica. Il resto dello slot, i buchi prima dei vettori e il padding fisico sono FF. Il vettore MSP dev'essere allineato a 8 e in RAM ammessa per la famiglia. Il reset è Thumb e il codice appartiene al payload. Il CRC32 è ISO-HDLC, test `123456789` = `CBF43926`. CRC32 e CRC16 misurano integrità. L'installazione di immagini richiede una fonte autorizzata.

## Contratto di trasferimento e confini

DMX v1 usa Start Code `0x91`, envelope `02 06 01`, CRC16 Modbus e comandi INITIATE, TRANSFER, FINALIZE, CANCEL. Si trasmette solo l'immagine logica. INITIATE porta SDI1, lunghezza e CRC16 dell'immagine; TRANSFER porta sessione, offset e dati. FINALIZE usa la stessa identità, dimensione e CRC16. Il protocollo usa almeno 50 INITIATE in una finestra di almeno 5 s; i parametri del file sono 1..480 byte per blocco, 20..1000 ms di gap e 7000..25000 ms di attesa. URC01 rispetta il maggiore fra il gap richiesto e quello del pacchetto. Il boot fa erase e program con i limiti compilati, verifica metadati e CRC e scrive l'unità SDC1 per ultima. Un frame perso lascia un buco e impedisce il commit. Un duplicato identico è idempotente. Il recupero parte con nuova sessione. Il successo broadcast conferma il completamento dell'invio; serve osservare il ricevente per confermare il commit.

L'identificazione MCU a bordo usa DBGMCU e capacità Flash locali dove disponibili. L'header descrive i limiti attesi del target ma non viene eseguito né copiato in Flash. Via USB la risposta HELLO permette di verificare la versione minima e confrontare la geometria. Il DMX broadcast v1 non offre lettura di versione, UID o esito dal destinatario. La compatibilità di versione boot minima DMX è quindi una condizione di qualifica del profilo e del banco. I ricevitori v1 verificano indipendentemente la versione wire, Product/Target, SDI1 e i propri limiti. Un requisito che necessita negoziazione o attestazione dal ricevente richiede una nuova capability di trasporto.

Gli errori sono distinti per versione, MCU, protocollo, capability, layout, descriptor e CRC. Un reader apre il file in base a magic e versione interna. Campi riservati non nulli, bit capability/trasporto sconosciuti o header di dimensione incoerente interrompono l'aggiornamento. Una famiglia o un protocollo già supportati consentono nuovi profili e Product ID senza una nuova build URC01. Modifiche incompatibili richiedono una nuova versione interna e aggiornamento del lettore. Riservare una nuova estensione per un contenitore con semantica incompatibile con ST2FW. I pacchetti ST2FW v3 sperimentali vanno rigenerati dal BIN canonico. ST2 legacy conserva il proprio formato e i propri strumenti.

## Device Catalog ed esportazione

`device_catalog.json` schema 1 contiene `mcus` (vendor, family, device, capacità, base, program unit) e `devices` (chiave profilo, identità, mappa, versione minima, capability e parametri). Ogni record JSON `regions` segue l'ordine `[offset, erase_bytes, unit_count, bank, kind]`. L'identità RSH7 del profilo di esempio è quella Studio Due. Se si esporta una variante con un'identità NFC diversa, selezionare un profilo conforme alla variante.

```sh
python3 -B tools/build_st2fw.py Release/ADSW100.application.bin /tmp/ADSW100.st2fw \
  --profile adsw100 --version 00020000 --nfc protocol/nfc/json/17FA_0060_00000001.json
```

La versione richiesta deve coincidere con il descriptor del BIN. Per aggiungere un prodotto, aggiungere un profilo al Device Catalog ed esportare il file con quel profilo. `tests/test_st2fw_universal.py` costruisce e verifica tre immagini ARM e un prodotto artificiale con Product mai compilato nell'Uploader, Target 7, Flash 256 KiB e parametri di trasferimento propri. Gli esempi reali sono generati in `Release/st2fw-v4`.
