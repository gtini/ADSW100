# Contratto HTTP ADSW100

Le rotte sono implementate nel firmware ADSW100 tramite lwIP HTTPD NO_SYS su TCP 80. Il frontend e le API usano la stessa origine. I payload di esempio qui sotto illustrano il formato, mentre sul dispositivo le risposte sono popolate dal firmware.

| Metodo e percorso | Contenuto |
| --- | --- |
| GET `/api/status.json` | Snapshot della connessione, identità, runtime e diagnostica. La UI deduce `offline` da un errore di comunicazione. |
| GET `/api/config.json` | Configurazione persistente, separata dallo stato corrente. |
| GET `/api/monitor.json?source=active` | Snapshot frame e sorgente. Valori ammessi per source: `active`, `dmx`, `artnet`, `sacn`. |
| POST `/api/config/dmx` | Patch JSON a `configuration`, inclusi i parametri condivisi Art-Net e sACN. |
| POST `/api/config/network` | Patch JSON a `network`. |
| POST `/api/relay/manual` | Imposta il modo globale con `{"enabled":true,"revision":0}`. |
| POST `/api/relay/output` | Imposta un'uscita con `{"index":1,"on":true,"revision":1}`. |

L’adapter `http.js` interroga la stessa origine, con timeout di 4 secondi. Lo stato viene aggiornato ogni 1,5 secondi a scheda visibile. Il Monitor si aggiorna nella sua vista quando Live update è attivo, con un nuovo campione al cambio sorgente. La configurazione operativa condivisa è letta all’avvio e riaggiornata aprendo i form. Durante un commit Web, la RAM visibile resta quella precedente fino al read-back. Un errore HTTP, incluso 404, produce dati non disponibili. Un errore di trasporto produce stato offline. I POST sono espliciti e la UI mostra il salvataggio solo dopo `200` con il gruppo canonico. Non ripete automaticamente un POST se la connessione si interrompe.

## Stato, identità e diagnostica

Esempio illustrativo di `status.json`. I valori seguenti sono esempi di payload per l’integrazione.

```json
{
  "connection": "online",
  "device": {
    "brand": "AXX-Systems", "model": "NODIM01", "firmware": "1.4.0",
    "manufacturerId": "0x17FA", "modelId": "0x0060",
    "uid": "17FA:00000001", "mac": "02:00:00:00:00:01"
  },
  "runtime": {
    "portMode": "in", "dmxAddress": 1, "activeSource": "dmx",
    "relayEnableCommand": true,
    "relayManualMode": true, "relayRevision": 1,
    "panel": { "dmx": "blink", "net": "unknown" },
    "relays": [true, false, true, false, false, true, false, true, false, true, false, false],
    "inputs": [true, false, true, false],
    "ethernet": [
      { "port": 1, "link": true, "activityCount": 157, "speedMbps": null },
      { "port": 2, "link": false, "activityCount": 0, "speedMbps": null }
    ],
    "network": {
      "dhcp": true, "ip": "192.0.2.42", "netmask": "255.255.255.0",
      "gateway": "192.0.2.1", "dns1": "192.0.2.53", "dns2": "198.51.100.53"
    }
  },
  "diagnostics": {
    "sources": {
      "dmx": { "state": "receiving", "universe": null },
      "artnet": { "state": "inactive", "universe": 0 },
      "sacn": { "state": "timeout", "universe": 1 }
    },
    "rdm": {
      "enabled": true, "validRequests": 24, "lateRequests": 0,
      "badPackets": 1, "busyRequests": 0
    }
  }
}
```

`null` indica un dato mancante, `false` un valore effettivamente letto come spento o inattivo. I 12 relè, i 4 ingressi e le 2 porte mantengono ordine fisso. DMX e NET accettano `on`, `off`, `blink`, `unknown`, `offline`. SYS deriva solo dal booleano `runtime.relayEnableCommand`. Gli stati sorgente sono `receiving`, `inactive`, `timeout`, `unknown`, `offline`. Il backend usa `timeout` solo se può distinguere un flusso scaduto da una sorgente mai osservata. In `runtime.network`, `dhcp: true` indica un lease corrente. In assenza di link o IPv4 corrente, `runtime.network` è `null`. Il flag DHCP configurato resta in `config.json`.

## Configurazione condivisa

Formato di `config.json`. Ogni POST contiene solo i campi modificati del gruppo interessato.

```json
{
  "configuration": {
    "dmxAddress": 1, "portMode": "in", "sourceMode": "auto",
    "autoPriority": 0, "artnetUniverse": 0, "sacnUniverse": 1,
    "sacnTransport": "multicast", "sacnMinPriority": 0,
    "displayAutoOff": true, "relayOffTime": 2
  },
  "network": {
    "dhcp": true, "ip": "192.0.2.100", "netmask": "255.255.255.0",
    "gateway": "192.0.2.1", "dns1": "192.0.2.53", "dns2": "0.0.0.0"
  }
}
```

- `dmxAddress` 1–512. Gli offset oltre 512 non identificano slot. `portMode` ammette `in`, `artnet`, `sacn`. Solo IN usa `sourceMode` (`dmx`, `artnet`, `sacn`, `auto`). In Node la sorgente del ruolo prevale senza cambiare il valore legacy.
- `autoPriority` da 0 a 5, ordine identico a `s_prio_tbl` in `relay_driver.c`. `artnetUniverse` 0–32767, `sacnUniverse` 1–63999, `sacnMinPriority` 0–200, `sacnTransport` multicast/unicast, `relayOffTime` 0–30 secondi. Il ritardo riguarda il rilascio automatico. I campi non applicabili alla modalità scelta restano conservati nella configurazione.
- IPv4 in decimale puntato nel JSON. La UI converte anche un prefisso statico da 1 a 31 in maschera. `CFG_ValidateValue` accetta maschere contigue anche ai due estremi, che il controllo operativo `Net_IsValidMask` segnala come non validi in statico. La UI applica l'intersezione per il salvataggio statico.
- Esito POST. `200` con `{ "configuration": {...} }` o `{ "network": {...} }` dopo scrittura e read-back EEPROM e pubblicazione della configurazione in RAM. `400` (`invalid_request`) per framing, tipo o valori non validi, `413` (`payload_too_large`) per body oltre 384 byte, `503` (`busy`) se la coda o i servizi prioritari sono occupati e `500` (`eeprom_error`) su errore di persistenza. Il passaggio all’indirizzo nuovo è differito di 500 ms per dare tempo al client di ricevere la risposta. Alla riconnessione rileggere `config.json`; il cambio di indirizzo può interrompere la connessione corrente.
- L'integrazione valida l'intera patch prima di applicarla tramite CFG e il salvataggio autorizzato, usando la stessa configurazione di pannello e RDM. Gli endpoint di configurazione non includono provisioning brand/menu code, replay RDM, reset o update.

## Controllo manuale relè

I due POST richiedono `Content-Type: application/json` e un singolo `Content-Length`. Il body è un oggetto di al massimo 96 byte, con i soli campi dell'esempio. `enabled` e `on` sono booleani JSON, `index` va da 1 a 12 e `revision` è il valore uint32 di `runtime.relayRevision` letto da `/api/status.json`.

La revisione cambia quando il Web o il pannello cambiano il modo o un target manuale. Un comando con revisione superata non modifica uno stato più recente. Una richiesta ripetuta il cui target coincide già ha esito idempotente. Il firmware esegue al massimo un POST per volta nella coda esistente. `runtime.relayManualMode` indica il modo effettivo.

| HTTP | Esito |
| --- | --- |
| 200 | `{"accepted":true}` dopo elaborazione nel main. La UI rilegge lo snapshot prima di confermare. Gli stati sono comandi logici e il circuito non ha feedback dei contatti. |
| 400 / 413 | `invalid_request` per schema, indice, revisione o framing non validi, `payload_too_large` oltre 96 byte. |
| 409 | `relay_state_changed` per un cambio concorrente, `relay_not_manual` se l'uscita è in automatico, `relay_in_progress` se una richiesta invertirebbe il target durante l'impulso o la guardia. |
| 503 | `busy` per POST concorrente o LCD fuori dalla HOME al momento dell'attivazione, `relay_unavailable` per comando RELAY_EN inattivo o uscita ancora sconosciuta. L'uscita dal manuale resta possibile anche con RELAY_EN inattivo. |
| 500 | `relay_error` se il driver rifiuta l'operazione nonostante i controlli applicativi. |

Lo stato manuale è condiviso con l'LCD. Il pannello segue ingresso e uscita remoti dalla HOME o dalla pagina manuale. Rotazione e click breve selezionano e cambiano il singolo relè, il click lungo torna in automatico. Il driver congela il target manuale dallo stato stabile all'ingresso. Il target automatico continua a seguire DMX, Art-Net o sACN e viene ripreso all'uscita. Impulsi in corso, guardie e OFF Time automatico continuano nel driver esistente. Refresh, chiusura del browser e perdita di rete lasciano il modo corrente. Il reset riporta il firmware in automatico con la procedura di avvio già esistente.

### Autorizzazione di accesso

La protezione è affidata al controllo di accesso dell'installazione. Il firmware ADSW100 espone HTTP su TCP 80 senza autenticazione o TLS. Le autorizzazioni devono coprire sia la pagina sia `POST /api/relay/manual` e `POST /api/relay/output`. Se l'accesso passa da un gateway, limitare la raggiungibilità diretta di TCP 80 al gateway stesso. `Content-Type` e il controllo di origine browser esistente servono alla validazione HTTP.

## Monitor

```json
{
  "source": "artnet", "state": "receiving", "universe": 0,
  "slots": [238, 104, 206, 35]
}
```

`slots[0]` indica lo slot DMX 1. Tutti i livelli sono interi 0–255. Un frame può contenere 0–512 slot effettivamente ricevuti, inclusi frame corti. Per uno slot mancante la UI visualizza un trattino. Quando la sorgente non è disponibile si usa `slots: []`. Lo zero ricevuto resta distinguibile da un dato mancante. La vista relè mappa da `dmxAddress`, anche quando si ispeziona una sorgente diversa da quella attiva. Il driver reale usa il livello maggiore di 127 come comando ON e azzera il target alla perdita della sorgente. La UI visualizza lo snapshot del comando logico fornito dal firmware.

## Evidenze dal firmware ADSW100

| Dato | Evidenza e lavoro di integrazione |
| --- | --- |
| Brand, modello e firmware | `Brand_Current()` e tabella in `cfg_io.c`, macro in `defs.h`. Il checkout esaminato dichiara 1.4.0. ESTA 0x17FA e RDM Model ID 0x0060 sono definiti nel firmware. |
| Relè | `Relay_GetOnMask()` / `rlyStatus[]` in `relay_driver.c`. Applicare una lettura coerente e rispettare `ST_UNKN`. Sono stati logici comandati, senza feedback dei contatti. |
| Ingressi | `GPIO_DigitalInputsActiveMask()` acquisisce GPIOE in una lettura. IN 01=PE5, IN 02=PE6, IN 03=PE8, IN 04=PE7. Gli optoisolatori TLP291 U11–U14 della rev. 1.1 portano il segnale a massa quando attivi. I pull-up da 2,2 kΩ sono esterni. Il firmware inizializza PE8 in USER CODE. Le etichette legacy CubeMX su PE5/6/7 restano generate e non sono usate per l’ordine applicativo. |
| LED pannello | SYS visualizza `runtime.relayEnableCommand`. Il MCU commuta PE4 / RL_ENABLE nel task da 1 ms per retriggerare il 74LVC1G123. Il booleano indica una commutazione entro gli ultimi due tick HAL, inclusa una tolleranza di un tick. Il circuito produce RELAY_EN a valle, senza feedback al MCU. DMX e NET conservano i rispettivi stati semantici. |
| DMX / Art-Net / sACN | Buffer pubblicato, conteggio e timeout DMX in `dmx_512.c`, viste slot in `artnet.c` e `sacn.c`. Il callback main-only usa la vista del frame pubblicato già usata dai relè. `active_proto` è accettato in Auto solo se la vista contiene ancora un frame valido. Le sorgenti senza dati sono `inactive` finché manca una distinzione affidabile tra frame scaduto e mai ricevuto. |
| RDM | `RDM_Init()` costruisce il UID da un EUI valido. `RDM_FormatDiagnostics()` espone enable, UID e contatori tra cui validi, tardivi, malformati e busy. L’endpoint usa uno snapshot strutturato degli stessi dati. L'ascolto RDM in Node resta legato alle finestre RX. |
| LAN9303 Link | `LAN9303_ReadPortDiagnostics()` legge la cache. Il campionatore verifica BYTE_TEST e legge due volte BMSR per PHY usando la seconda lettura. Stato con validità separata per porta. La configurazione Ethernet corrente continua a usare `LAN9303_GetLinkState()` aggregato. PHY1 corrisponde a J1, PHY2 a J3. |
| LAN9303 Activity | Il getter accumula un contatore a 32 bit per porta da RX/TX OK read-to-clear, con gli stessi registri RSH7: 0818/0853 per PHY1 e 0C18/0C53 per PHY2. Un errore BMSR invalida quella porta. Un errore dei contatori invalida la sola activity, con accumulo delle letture riuscite. L’adapter usa la variazione del contatore su campioni validi consecutivi, incluso il wrap. Lo stato al primo campione e dopo un errore resta sconosciuto. |
| IP, DHCP e MAC | `network.c` e `gnetif` hanno un'unica interfaccia logica, configurazione, indirizzo corrente e DNS. `rdm.c` usa `dhcp_supplied_address` per il lease attivo. |

## Integrazione LAN9303 e verifica sul target

Lo schema rev. 1.1 associa J1 verde a LED1 e ambra a LED0. J3 verde a LED4 e ambra a LED3. ADSW100 e RSH7 programmano `LED_CFG` (0x1BC) con `LED_FUN=10b` e abilitano LED0/1/3/4. In questa modalità l’uscita verde del connettore indica link/activity e quella ambra la velocità. La Web UI mantiene la convenzione grafica di RSH7, con link ambra e attività verde calcolata dai contatori. La UI non legge direttamente i LED del connettore. Vedi [datasheet Microchip, tabella 12-1 e §§13.4.2.11, 13.4.2.27](https://ww1.microchip.com/downloads/en/DeviceDoc/00002308A.pdf).

Il campionatore diagnostico esegue un gruppo di accessi per passaggio nel main e pubblica una cache ogni secondo circa. Gli handler HTTP non accedono a MDIO. Cache oltre tre secondi e letture fallite risultano ignote. Le singole transazioni MDIO hanno un limite di 2 ms. L’accesso indiretto completa il suo scambio sul gateway CSR prima di cedere, per mantenere il proprietario del gateway univoco. `speedMbps` resta `null` finché è verificata la lettura separata della velocità.

## Limiti HTTP e memoria

- Quattro stati HTTPD in pool e quattro buffer JSON da 2.432 byte. Body POST massimo 384 byte, buffer di assemblaggio richiesta HTTPD 1.536 byte, niente keep-alive HTTP. TCP MSS 536 byte, finestra RX 2.144 byte e buffer TX 1.072 byte secondo il profilo lwIP in uso. Heap lwIP riservato in D2 di 16 KiB.
- `Content-Type: application/json` e un solo `Content-Length` obbligatori per i POST. Valori JSON scalari secondo schema e testo ASCII per enum e IPv4 canonici. Trasferimento chunked, campi duplicati o sconosciuti e valori fuori range sono rifiutati.
- API `Cache-Control: no-store`. Asset con dimensione nota in ROM, `no-cache` per HTML e codice applicativo e `max-age=3600` per Bootstrap. I payload dinamici vengono copiati nelle code TCP prima di rilasciare il buffer statico.
- Web UI per la LAN di gestione. La porta HTTP è in chiaro, senza autenticazione. La UI non invia richieste a origini esterne e non espone comandi di provisioning.
- Restano misure fisiche di latenza DMX/RDM, high-water mark RAM/stack, campionamento Ethernet e convivenza durante salvataggi e download concorrenti. La persistenza EEPROM usa ancora le primitive sincrone del firmware, dal main dopo l’uscita dal callback HTTP.

### Diagnostica CDC

`web?` restituisce l’ultima operazione registrata dal percorso POST senza leggere il bus I²C. Mostra codice HTTP, ritorno HAL (`0 OK`, `1 ERROR`, `2 BUSY`, `3 TIMEOUT`, `-1` se il salvataggio non è stato chiamato), maschera dei campi CFG, Source Mode e Port Mode se presenti, fase EEPROM e offset. `verify=1` indica read-back verificato, `0` una discrepanza e `-1` verifica non completata. `ee?` e `nfc?` completano la diagnosi del bus e dei metadati.
