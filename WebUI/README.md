# ADSW100 Web UI embedded

Il firmware avvia il server lwIP su TCP 80 dopo l’inizializzazione della rete. Aprire `http://<IP-ADSW100>/` dal browser. Home, Monitor, Configuration, Network e Service usano asset locali e il [contratto HTTP implementato](API.md). Marca e modello arrivano dalla tabella firmware; il tema Dark/Light è una preferenza del browser.

## Asset e build

Il generatore deriva dal processo RSH7 al commit `9ab7a6ad214e2ad19fa6217fa230f59920de8d8c`. La build usa HTTPD e FS di STM32Cube H7 V1.13.0 / lwIP 2.2.1, la stessa versione di ADSW100. Il porting mantiene una piccola estensione HTTPD per delimitare i POST e riprendere la risposta dopo il commit nel main.

```sh
python3 WebUI/generate_fsdata.py
python3 WebUI/generate_fsdata.py --check
```

Il generatore ammette soltanto `index.html`, `style.css`, `app.js`, `http.js` e `vendor/bootstrap.min.css`. Nel filesystem ROM non entrano test, documentazione o demo. Il risultato `fsdata.inc` è incluso da `fs.c` e non va compilato come sorgente a sé. La build Release di CubeIDE rigenera automaticamente gli asset quando cambiano e li include in `ADSW100.factory.hex`. Per Debug è disponibile il comando manuale sopra. Il linker e il layout Flash ADSW100 sono quelli del progetto.

Per ispezionare solo il frontend da Mac, dalla radice del repository:

```sh
python3 -m http.server 8765 --bind 127.0.0.1 --directory WebUI
```

Il server statico non espone le API del dispositivo. Mostra le viste con dati non disponibili.

## Ingombro build ARM

| Configurazione | Flash immagine BIN | BSS + data da `size` |
| --- | ---: | ---: |
| Release, correzione salvataggio e CONN | 447.312 B | 88.691 B |
| Debug | 547.320 B | 88.651 B |

Release usa circa il 21% dei 2 MiB Flash e aggiunge 314.264 B rispetto alla build Release precedente di 133.048 B. Gli asset occupano circa 288 KiB. Dal map Release, i buffer HTTP statici per risposte, richiesta, POST e pool connessioni occupano circa 12,3 KiB. Il pool RX Ethernet termina a `0x30004A43`, prima dell’heap lwIP `0x30006000..0x3000A000`. Il report GCC `-fstack-usage` indica 272 B per il frame locale di `fs_open_custom` in Release, esclusi chiamanti, funzioni chiamate e interrupt. Stack high-water e picco heap restano misure da banco.

## Test software

```sh
node --test WebUI/tests/http.test.cjs
python3 tests/test_web_server.py
python3 tests/test_web_diagnostics.py
python3 tests/test_stabilization.py
python3 tests/test_nfc.py
```

`test_web_server.py` usa HTTPD e TCP lwIP reali in loopback host con periferiche stub, anche per asset ROM, frammentazione POST, BUSY, validazione e guasti di salvataggio. La prova GPIO/LAN9303 usa registri simulati. Le regressioni EEPROM esercitano persistenza del candidato, read-back e conservazione della RAM su errore. Queste prove precedono il collaudo fisico.

## Collaudo su banco

1. Salvare i valori correnti della configurazione. Scollegare DMX, entrare in USB DFU ROM ST e programmare l’HEX di Release. Per usare il BIN impostare base `0x08000000`. Uscire dalla modalità DFU e verificare l’avvio.
2. Collegare Ethernet. Leggere l’IP da pannello oppure dal lease DHCP e aprirlo nel browser. Confrontare marca, modello, MAC e UID RDM.
3. Accedere come operatore autorizzato secondo il [contratto HTTP](API.md#autorizzazione-di-accesso). In Home premere **Enable manual**, provare ON e OFF per ciascuna uscita e confrontare LED Web, LCD e contatti. Controllare che duplicati e comandi durante la guardia non anticipino l'impulso. Ripetere dopo refresh, da due client, con perdita di rete e passaggio AUTO → MANUAL → AUTO con e senza sorgente. Verificare l'uscita dal pannello LCD e che un reboot ripristini l'automatico. Attivare anche i quattro ingressi singolarmente (PE5/PE6/PE8/PE7) e osservare DMX, NET e SYS. SYS indica l'attività del comando periodico PE4 / RELAY_EN.
4. Usare un cavo per volta e scollegare/ricollegare J1 e J3. Con entrambi collegati, generare traffico su ciascuna porta e confrontare link e activity Web. Verificare che l’IP sia unico.
5. In Monitor confrontare valori noti DMX, Art-Net e sACN, inclusi frame corti, universo Art-Net zero e perdita della sorgente. Provare la vista a 12 canali e quella a 512 slot.
6. Con Port Mode IN, provare Source Mode sACN → Auto → DMX → Art-Net → sACN. Dopo il primo salvataggio leggere `web?` su CDC. Rileggere poi dopo riavvio e controllare brand, MAC, rete e Port Mode. Provare anche i ruoli Node e ripristinare i valori iniziali.
7. Concordare un indirizzo statico libero e i parametri della rete di prova. Passare da DHCP a statico, riconnettersi al nuovo IP, verificare la configurazione e ripristinare DHCP. Il cambio di IP può chiudere la connessione HTTP.
8. Stressare con più schede Web e Monitor live, mentre girano DMX IN, RDM e ciascun ruolo Node. Includere almeno un salvataggio, traffico sulle due Ethernet e prove BUSY con pannello aperto. Misurare turnaround RDM, BREAK/MAB/refresh Node, impulsi relè, pause del main, watchdog e memoria. Ripetere con NFC/RTC/CDC attivi.

Il collaudo usa la configurazione esistente senza Init Memory o cancellazione EEPROM.
