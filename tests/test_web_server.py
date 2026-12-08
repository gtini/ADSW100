"""Esercita HTTPD e ROM reali su TCP loopback lwIP, con periferiche sostituite da stub."""

import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LWIP = ROOT / "Middlewares/Third_Party/LwIP/src"

OPTS = """
#define NO_SYS 1
#define SYS_LIGHTWEIGHT_PROT 0
#define LWIP_DONT_PROVIDE_BYTEORDER_FUNCTIONS 1
#define MEM_ALIGNMENT 8
#define LWIP_SOCKET 0
#define LWIP_NETCONN 0
#define LWIP_NETIF_LOOPBACK 1
#define LWIP_NETIF_LOOPBACK_MULTITHREADING 0
#define LWIP_DHCP 1
#define LWIP_DNS 1
#define LWIP_HTTPD_SUPPORT_POST 1
#define LWIP_HTTPD_CUSTOM_FILES 1
#define LWIP_HTTPD_CGI 1
#define LWIP_HTTPD_DYNAMIC_HEADERS 1
#define LWIP_HTTPD_SUPPORT_EXTSTATUS 1
#define LWIP_HTTPD_SUPPORT_V09 0
#define LWIP_HTTPD_FILE_EXTENSION 1
#define LWIP_HTTPD_REQ_BUFSIZE 1536
#define LWIP_HTTPD_MAX_REQ_LENGTH 1536
#define HTTPD_USE_MEM_POOL 1
#define MEMP_NUM_PARALLEL_HTTPD_CONNS 4
#define HTTPD_POLL_INTERVAL 2
#define HTTPD_FSDATA_FILE "fsdata.inc"
#define MEM_SIZE (16 * 1024)
#define MEMP_NUM_TCP_PCB 8
#define LWIP_RAND() ((u32_t)rand())
"""

STUBS = """
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>

typedef enum { HAL_OK, HAL_ERROR, HAL_BUSY } HAL_StatusTypeDef;
typedef enum { CFG_DMX_ADDRESS, CFG_DMX_PORT_MODE, CFG_SOURCE_MODE,
    CFG_ARTNET_UNIVERSE, CFG_SACN_UNIVERSE, CFG_SACN_TRANSPORT,
    CFG_SACN_PRIORITY, CFG_AUTO_PRIORITY, CFG_DISPLAY_AUTO_OFF, CFG_OFF_TIME,
    CFG_USE_DHCP, CFG_IP, CFG_MASK, CFG_GATEWAY, CFG_DNS1, CFG_DNS2,
    CFG_PARAMETER_COUNT } cfg_parameter_t;
typedef struct { const char *manufacturer, *model; } brand_info_t;
typedef struct { uint8_t uid[6]; uint32_t valid, late, malformed, busy; bool enabled; } rdm_diagnostics_t;
typedef struct { uint8_t link_valid, link_up, activity_valid; uint32_t activity_count; } LAN9303_PortDiagnostics;
#define FW_VERSION_STR "1.4.0"
#define BRAND_ESTA_MANUFACTURER_ID 0x17FAu
#define ADSW_RDM_MODEL_ID 96u
#define DMX_PORT_ARTNET_NODE 1u
#define DMX_PORT_SACN_NODE 2u
#define N_RLY 12u
#define ST_UNKN 0
extern uint8_t active_proto, dmx_port_mode, dmx_mode, rlyStatus[N_RLY];
extern uint16_t dmx_address, dmx_timeout, artnet_universe, sacn_universe;
extern volatile bool ee_nfc_bus_reserved;
uint32_t HAL_GetTick(void);
static inline uint32_t __get_PRIMASK(void) { return 0; }
static inline void __disable_irq(void) {}
static inline void __set_PRIMASK(uint32_t primask) { (void)primask; }
bool CFG_GetValue(cfg_parameter_t, uint32_t *);
bool CFG_SetValue(cfg_parameter_t, uint32_t);
bool CFG_ValidateValue(cfg_parameter_t, uint32_t);
HAL_StatusTypeDef EE_SaveConfigCandidate(const uint32_t *, uint32_t);
void EE_FormatCandidateDiagnostics(char *, size_t);
bool Relay_EnableCommandActive(void);
bool DMX512_BusBusy(void);
bool RDM_SavePending(void);
bool UI_ConfigActive(void);
void NET_ScheduleApply(void);
const char *NET_LED_State(void);
const brand_info_t *Brand_Current(void);
void RDM_GetDiagnostics(rdm_diagnostics_t *);
uint16_t Relay_GetSource(uint8_t, const uint8_t **);
uint16_t Relay_GetOnMask(void);
bool Relay_ManualActive(void);
uint32_t Relay_ManualRevision(void);
void Relay_ManualEnter(void);
void Relay_ManualExit(void);
typedef enum { RELAY_MANUAL_OK, RELAY_MANUAL_INVALID, RELAY_MANUAL_UNAVAILABLE,
               RELAY_MANUAL_BUSY } relay_manual_result_t;
relay_manual_result_t Relay_ManualSetOutput(uint8_t, bool);
void LAN9303_ReadPortDiagnostics(LAN9303_PortDiagnostics [2]);
void LAN9303_DiagnosticsService(void);
"""

HARNESS = r"""
#include "h_files.h"
#include "web_server.h"
#include "lwip/init.h"
#include "lwip/tcp.h"
#include "lwip/timeouts.h"
#include "lwip/netif.h"
#include <assert.h>
#include <stdlib.h>

struct netif gnetif;
static uint32_t tick;
static unsigned brand, commits, applies;
static bool save_error, panel_busy, rdm_pending, mdio_error, save_busy;
static bool manual, pulse_busy, watchdog_active = true;
static uint16_t relay_mask = 0x555;
static uint32_t relay_revision;
volatile bool ee_nfc_bus_reserved;
uint8_t active_proto = 1, dmx_port_mode, dmx_mode = 3, rlyStatus[N_RLY];
uint16_t dmx_address = 1, dmx_timeout = 3, artnet_universe, sacn_universe = 1;
static uint32_t cfg[CFG_PARAMETER_COUNT] = {1,0,3,0,1,0,0,0,1,2,1,0,0,0,0,0};
static uint8_t frames[3][512];
static uint16_t lengths[3] = {4, 512, 0};

uint32_t sys_now(void) { return tick; }
uint32_t HAL_GetTick(void) { return tick; }
bool CFG_GetValue(cfg_parameter_t key, uint32_t *out) { *out = cfg[key]; return true; }
bool CFG_SetValue(cfg_parameter_t key, uint32_t value)
{
    cfg[key] = value;
    if (key == CFG_DMX_ADDRESS) dmx_address = (uint16_t)value;
    return true;
}
HAL_StatusTypeDef EE_SaveConfigCandidate(const uint32_t *candidate, uint32_t mask)
{
    ++commits;
    /* Prima dell'esito, nessuna pubblicazione tramite CFG. */
    assert(cfg[CFG_DMX_ADDRESS] == dmx_address);
    assert(candidate != cfg && mask);
    return save_busy ? HAL_BUSY : save_error ? HAL_ERROR : HAL_OK;
}
bool DMX512_BusBusy(void) { return false; }
bool UI_ConfigActive(void) { return panel_busy; }
bool Relay_EnableCommandActive(void) { return watchdog_active; }
void EE_FormatCandidateDiagnostics(char *out, size_t capacity)
{
    snprintf(out, capacity, "stage=fixture verify=%d", save_error ? 0 : save_busy ? -1 : 1);
}
bool RDM_SavePending(void) { return rdm_pending; }
void NET_ScheduleApply(void) { ++applies; }
const char *NET_LED_State(void) { return "blink"; }
const brand_info_t *Brand_Current(void)
{
    static const brand_info_t names[] = {
        {"AXX-Systems", "NODIM01"}, {"Videlio HMS", "ADSW100"}, {"Generic", "NODIM01"}
    };
    return &names[brand];
}
void RDM_GetDiagnostics(rdm_diagnostics_t *rdm)
{
    *rdm = (rdm_diagnostics_t){ .uid={0x17,0xFA,0,0,0,1}, .enabled=true, .valid=9, .late=2, .malformed=1 };
}
uint16_t Relay_GetSource(uint8_t src, const uint8_t **view) { *view = frames[src]; return lengths[src]; }
uint16_t Relay_GetOnMask(void) { return relay_mask; }
bool Relay_ManualActive(void) { return manual; }
uint32_t Relay_ManualRevision(void) { return relay_revision; }
void Relay_ManualEnter(void) { assert(!manual); manual = true; ++relay_revision; }
void Relay_ManualExit(void) { assert(manual); manual = false; ++relay_revision; }
relay_manual_result_t Relay_ManualSetOutput(uint8_t i, bool on)
{
    assert(manual && i < N_RLY);
    if (rlyStatus[i] == ST_UNKN) return RELAY_MANUAL_UNAVAILABLE;
    uint16_t bit = 1u << i;
    if (((relay_mask & bit) != 0u) != on)
    {
        if (pulse_busy) return RELAY_MANUAL_BUSY;
        relay_mask ^= bit;
        ++relay_revision;
    }
    return RELAY_MANUAL_OK;
}
uint8_t GPIO_DigitalInputsActiveMask(void) { return 9; }
void LAN9303_DiagnosticsService(void) {}
void LAN9303_ReadPortDiagnostics(LAN9303_PortDiagnostics ports[2])
{
    ports[0] = (LAN9303_PortDiagnostics){1,1,1,19};
    ports[1] = (LAN9303_PortDiagnostics){!mdio_error,0,!mdio_error,0};
}

static char received[340000];
static size_t received_size;
static bool completed;
static const char *request;
static unsigned split;
static struct tcp_pcb *client;

static err_t Receive(void *arg, struct tcp_pcb *pcb, struct pbuf *p, err_t err)
{
    (void)arg;
    assert(err == ERR_OK);
    if (!p)
    {
        completed = true;
        client = NULL;
        assert(tcp_close(pcb) == ERR_OK);
        return ERR_OK;
    }
    assert(received_size + p->tot_len < sizeof received);
    received_size += pbuf_copy_partial(p, received + received_size, p->tot_len, 0);
    received[received_size] = 0;
    tcp_recved(pcb, p->tot_len);
    pbuf_free(p);
    return ERR_OK;
}

static err_t Connected(void *arg, struct tcp_pcb *pcb, err_t err)
{
    (void)arg;
    assert(err == ERR_OK);
    tcp_recv(pcb, Receive);
    assert(tcp_write(pcb, request, split ? split : strlen(request), TCP_WRITE_FLAG_COPY) == ERR_OK);
    assert(tcp_output(pcb) == ERR_OK);
    return ERR_OK;
}

static void Pump(bool service, unsigned milliseconds)
{
    for (unsigned i = 0; i < milliseconds; ++i)
    {
        netif_poll_all();
        sys_check_timeouts();
        if (service) WebServer_Service();
        ++tick;
    }
}

static void Start(const char *input, unsigned cut)
{
    request = input;
    split = cut;
    completed = false;
    received_size = 0;
    received[0] = 0;
    client = tcp_new();
    assert(client);
    ip_addr_t loop;
    IP_ADDR4(&loop, 127, 0, 0, 1);
    assert(tcp_connect(client, &loop, 80, Connected) == ERR_OK);
    Pump(false, 15);
    if (cut)
    {
        assert(client);
        assert(tcp_write(client, request + cut, strlen(request + cut), TCP_WRITE_FLAG_COPY) == ERR_OK);
        assert(tcp_output(client) == ERR_OK);
        Pump(false, 15);
    }
}

static void Result(int code, const char *part)
{
    for (unsigned i = 0; i < 4500u && !completed; ++i) Pump(true, 1);
    if (!completed) fprintf(stderr, "Timeout per %s, bytes=%zu\n", request, received_size);
    assert(completed);
    char status[16];
    snprintf(status, sizeof status, "HTTP/1.0 %d", code);
    if (strncmp(received, status, strlen(status)) || !strstr(received, part))
        fprintf(stderr, "Risposta inattesa per %s\n%.400s\n", request, received);
    assert(!strncmp(received, status, strlen(status)) && strstr(received, part));
    Pump(false, 10);
}

static void Get(const char *url, int code, const char *part)
{
    char input[256];
    snprintf(input, sizeof input, "GET %s HTTP/1.1\r\nHost: localhost\r\n\r\n", url);
    Start(input, 0);
    Result(code, part);
}

static char input[1280];
static void Post(const char *path, const char *body, const char *extra, bool fragmented)
{
    int head = snprintf(input, sizeof input, "POST %s HTTP/1.1\r\nHost: localhost\r\n"
                        "Content-Type: application/json\r\nContent-Length: %zu\r\n%s\r\n",
                        path, strlen(body), extra);
    assert(head > 0 && (size_t)head + strlen(body) < sizeof input);
    strcpy(input + head, body);
    Start(input, fragmented ? (unsigned)head + 3u : 0u);
}

static void TestRelays(void)
{
    const char *mode = "/api/relay/manual", *output = "/api/relay/output";
    const char *enable = "{\"enabled\":true,\"revision\":0}";
    unsigned saved_commits = commits;
    uint32_t cfg_before[CFG_PARAMETER_COUNT];
    memcpy(cfg_before, cfg, sizeof cfg_before);
    Get("/api/status.json", 200, "\"relayManualMode\":false,\"relayRevision\":0");
    Post(mode, enable, "Sec-Fetch-Site: cross-site\r\n", false); Result(400, "invalid_request");
    Get(mode, 404, "not_found");
    Post(output, "{\"index\":1,\"on\":true,\"revision\":0}", "", true);
    Result(409, "relay_not_manual");
    panel_busy = true;
    Post(mode, enable, "", false); Result(503, "busy");
    panel_busy = false;
    watchdog_active = false;
    Post(mode, enable, "", false); Result(503, "relay_unavailable");
    watchdog_active = true;

    Post(mode, enable, "", true);
    assert(!manual && !completed); /* La callback ha solo accodato. */
    struct tcp_pcb *first = client;
    Post(mode, enable, "", false); /* Secondo client su un altro PCB. */
    Pump(false, 40);
    assert(completed && strstr(received, "503 Service Unavailable") && !manual);
    client = first; completed = false; received_size = 0; received[0] = 0;
    Result(200, "\"accepted\":true");
    assert(manual && relay_revision == 1);
    Post(mode, enable, "", false); Result(200, "\"accepted\":true");
    assert(relay_revision == 1);

    const char *invalid[] = {
        "{\"index\":0,\"on\":true,\"revision\":1}", "{\"index\":13,\"on\":true,\"revision\":1}",
        "{\"index\":1,\"on\":1,\"revision\":1}", "{\"index\":1,\"on\":true}",
        "{\"index\":1,\"on\":true,\"revision\":1,\"on\":false}",
        "{\"index\":01,\"on\":true,\"revision\":1}", "{\"index\":1,\"on\":true,\"revision\":4294967296}",
        "{\"index\":1,\"on\":true,\"revision\":1}{}", "{\"index\":1,\"on\":true,\"revision\":1,\"all\":true}"
    };
    for (unsigned i = 0; i < sizeof invalid / sizeof *invalid; ++i)
    {
        Post(output, invalid[i], "", false); Result(400, "invalid_request");
    }
    char big[98]; memset(big, ' ', 97); big[97] = 0;
    Post(output, big, "", false); Result(413, "payload_too_large");
    Post(output, "{\"index\":12,\"on\":true,\"revision\":1}", "", false);
    Result(503, "relay_unavailable");
    rlyStatus[11] = 1;
    pulse_busy = true;
    Post(output, "{\"index\":2,\"on\":true,\"revision\":1}", "", false);
    Result(409, "relay_in_progress");
    pulse_busy = false;
    char body[96];
    for (unsigned i = 1; i <= N_RLY; ++i)
    {
        for (unsigned on = 0; on <= 1; ++on)
        {
            snprintf(body, sizeof body, "{\"index\":%u,\"on\":%s,\"revision\":%lu}",
                     i, on ? "true" : "false", (unsigned long)relay_revision);
            Post(output, body, "", false); Result(200, "\"accepted\":true");
            assert(((relay_mask >> (i - 1)) & 1u) == on);
            uint32_t revision = relay_revision;
            Post(output, body, "", false); Result(200, "\"accepted\":true");
            assert(relay_revision == revision);
        }
    }
    assert(relay_mask == 0xfff);
    Get("/api/status.json", 200, "\"relays\":[true,true,true,true,true,true,true,true,true,true,true,true]");
    Post(output, "{\"index\":1,\"on\":false,\"revision\":1}", "", true);
    Result(409, "relay_state_changed");
    snprintf(body, sizeof body, "{\"index\":1,\"on\":false,\"revision\":%lu}", (unsigned long)relay_revision);
    Post(output, body, "", false);
    Relay_ManualExit(); /* Pannello locale prima dell'esecuzione main. */
    Result(409, "relay_not_manual");
    Relay_ManualEnter();
    snprintf(body, sizeof body, "{\"enabled\":false,\"revision\":%lu}", (unsigned long)relay_revision);
    watchdog_active = false; /* Deve essere comunque possibile uscire dal manuale. */
    Post(mode, body, "", true); Result(200, "\"accepted\":true");
    assert(!manual && commits == saved_commits && !memcmp(cfg, cfg_before, sizeof cfg));
    puts("WEB_RELAY: nessuna chiave locale, 12 uscite, framing, duplicati, due TCP, pannello e zero EEPROM PASS");
}

int main(void)
{
    lwip_init();
    ip4_addr_t ip, mask, gw;
    IP4_ADDR(&ip,192,0,2,42); IP4_ADDR(&mask,255,255,255,0); IP4_ADDR(&gw,192,0,2,1);
    netif_set_addr(&gnetif, &ip, &mask, &gw);
    gnetif.flags |= NETIF_FLAG_LINK_UP;
    gnetif.hwaddr_len = 6;
    frames[0][1] = 127; frames[0][2] = 128; frames[0][3] = 255;
    memset(frames[1],255,sizeof frames[1]);
    memset(rlyStatus,1,sizeof rlyStatus);
    rlyStatus[11] = ST_UNKN;
    WebServer_Init();

    Get("/", 200, "ADSW100 Web UI");
    Get("/vendor/bootstrap.min.css", 200, "Bootstrap  v5.3.3");
    Get("/http.js", 200, "/api/status.json");
    Get("/app.js", 200, "monitor-scope");
    Get("/style.css", 200, ".monitor-channels-grid");
    Get("/demo.js", 404, "not_found");
    Get("/api/status.json", 200, "\"brand\":\"AXX-Systems\",\"model\":\"NODIM01\"");
    assert(strstr(received,"\"inputs\":[true,false,false,true]"));
    assert(strstr(received,"\"relayEnableCommand\":true"));
    assert(strstr(received,"\"relays\":[true,false,true,false,true,false,true,false,true,false,true,null]"));
    assert(strstr(received,"\"activityCount\":19") && strstr(received,"\"connection\":\"online\""));
    assert(strstr(received,"\"uid\":\"17FA:00000001\"") && strstr(received,"\"ip\":\"192.0.2.42\""));
    brand = 1;
    mdio_error = true;
    Get("/api/status.json",200,"\"brand\":\"Videlio HMS\",\"model\":\"ADSW100\"");
    assert(strstr(received,"\"port\":2,\"link\":null,\"activityCount\":null"));
    brand = 2;
    Get("/api/status.json",200,"\"brand\":\"Generic\",\"model\":\"NODIM01\"");
    Get("/api/config.json", 200, "\"dmxAddress\":1");
    Get("/api/monitor.json?source=dmx", 200, "\"slots\":[0,127,128,255]");
    Get("/api/monitor.json?source=sacn", 200, "\"state\":\"inactive\",\"universe\":1,\"slots\":[]");
    Get("/api/monitor.json?source=active", 200, "\"source\":\"artnet\",\"state\":\"receiving\",\"universe\":0");
    char *slots = strstr(received, "\"slots\":[");
    assert(slots && strchr(slots, ']') - slots == 9 + 512 * 4 - 1);
    lengths[1] = 0;
    Get("/api/monitor.json?source=active", 200, "\"source\":null,\"state\":\"inactive\"");
    Get("/api/monitor.json?source=bad", 400, "invalid_request");

    Post("/api/config/dmx", "{\"dmxAddress\":512}", "", true);
    assert(!commits && !completed && dmx_address == 1);
    Result(200, "\"dmxAddress\":512");
    assert(commits == 1 && applies == 1 && dmx_address == 512);
    const char *invalid[] = {
        "{\"dmxAddress\":513}", "{\"dmxAddress\":1,\"dmxAddress\":2}", "{\"dmxAddress\":true}",
        "{\"dmxAddress\":01}", "{\"dmxAddress\":4294967296}", "{\"brand\":1}", "{\"menu_code\":0}",
        "{\"sourceMode\":\"auto\",}", "{\"dmxAddress\":2} {}", "{\"dmxAddress\": [2]}"
    };
    for (unsigned i = 0; i < sizeof invalid/sizeof invalid[0]; ++i)
    {
        Post("/api/config/dmx", invalid[i], "", false);
        Result(400,"invalid_request");
    }
    Post("/api/config/dmx","{\"dmxAddress\":2}","Content-Length: 16\r\n",false);
    Result(400, "invalid_request");
    Post("/api/config/dmx","{\"dmxAddress\":2}","Transfer-Encoding: chunked\r\n",false);
    Result(400, "invalid_request");
    Post("/api/config/dmx","{\"dmxAddress\":2}","Sec-Fetch-Site: cross-site\r\n",false);
    Result(400, "invalid_request");
    char big[401];
    memset(big,' ',400); big[400]=0;
    Post("/api/config/dmx",big,"",false);
    Result(413,"payload_too_large");
    assert(commits == 1 && dmx_address == 512);
    Post("/api/config/network","{\"dhcp\":false}","",false);
    Result(400,"invalid_request");
    save_error = true;
    Post("/api/config/dmx","{\"dmxAddress\":2}","",false);
    Result(500,"eeprom_error");
    assert(dmx_address == 512 && applies == 1);
    save_error = false;
    panel_busy = true;
    Post("/api/config/dmx","{\"dmxAddress\":2}","",false);
    Result(503,"busy");
    panel_busy = false;
    rdm_pending = true;
    Post("/api/config/dmx","{\"dmxAddress\":2}","",false);
    Result(503,"busy");
    rdm_pending = false;
    ee_nfc_bus_reserved = true;
    Post("/api/config/dmx","{\"dmxAddress\":2}","",false);
    Result(503,"busy");
    ee_nfc_bus_reserved = false;
    assert(commits == 2 && dmx_address == 512);
    Post("/api/config/network","{\"dhcp\":false,\"ip\":\"192.0.2.43\",\"netmask\":\"255.255.255.0\"}","",true);
    Result(200,"\"dhcp\":false,\"ip\":\"192.0.2.43\"");
    assert(WebServer_HoldNetworkApply());
    Get("/api/status.json", 200, "\"ip\":\"192.0.2.42\"");
    Pump(true, 501);
    assert(!WebServer_HoldNetworkApply());
    Post("/api/config/network","{\"dhcp\":true}","",false);
    Result(200,"\"dhcp\":true");
    Post("/api/config/dmx","{\"sourceMode\":\"auto\"}","",true);
    Result(200,"\"sourceMode\":\"auto\"");
    Post("/api/config/dmx","{\"portMode\":\"sacn\"}","",true);
    Result(200,"\"portMode\":\"sacn\"");
    assert(cfg[CFG_SOURCE_MODE]==3 && cfg[CFG_DMX_PORT_MODE]==2);
    save_busy = true;
    Post("/api/config/dmx","{\"sourceMode\":\"dmx\"}","",false);
    Result(503,"busy");
    char diagnostic[200];
    WebServer_FormatDiagnostics(diagnostic, sizeof diagnostic);
    assert(strstr(diagnostic,"http=503") && strstr(diagnostic,"source=0") && cfg[CFG_SOURCE_MODE]==3);
    printf("WEB_HTTP: ROM, status, config, monitor, POST, framing, BUSY, EEPROM e cambio IP PASS\n");
    TestRelays();
}
"""

with tempfile.TemporaryDirectory() as directory:
    tmp = Path(directory)
    (tmp / "arch").mkdir()
    (tmp / "arch/cc.h").write_text("#include <stdint.h>\n#include <stdio.h>\n#include <stdlib.h>\n")
    (tmp / "h_files.h").write_text(STUBS)
    (tmp / "gpio.h").write_text("#include <stdint.h>\nuint8_t GPIO_DigitalInputsActiveMask(void);\n")
    (tmp / "lwipopts.h").write_text(OPTS)
    cfg = (ROOT / "Core/Src/cfg_io.c").read_text()
    validator = cfg[cfg.index("bool CFG_ValidateValue("):cfg.index("bool CFG_SetValue(")]
    (tmp / "test.c").write_text(HARNESS + validator)
    sources = [tmp / "test.c", ROOT / "Core/Src/web_server.c",
               LWIP / "apps/http/httpd.c", LWIP / "apps/http/fs.c",
               *sorted((LWIP / "core").glob("*.c")), *sorted((LWIP / "core/ipv4").glob("*.c")),
               LWIP / "netif/ethernet.c"]
    executable = tmp / "test"
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-O1", "-g", "-fsanitize=address,undefined",
                    "-I", str(tmp), "-I", str(LWIP / "include"), "-I", str(ROOT / "Core/Inc"),
                    *map(str, sources), "-o", str(executable)], check=True)
    subprocess.run([str(executable)], check=True, cwd=tmp)
