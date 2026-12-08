/* Interfaccia ADSW100 su lwIP HTTPD NO_SYS, asset e CGI sul modello RSH7. */
#include "h_files.h"
#include "gpio.h"
#include "web_server.h"
#include "lwip/apps/fs.h"
#include "lwip/apps/httpd.h"
#include "lwip/dhcp.h"
#include "lwip/dns.h"
#include <stdarg.h>

#define WEB_BODY_MAX 384u
#define WEB_RELAY_BODY_MAX 96u
#define WEB_RESPONSE_MAX 2432u
#define WEB_RESPONSE_SLOTS MEMP_NUM_PARALLEL_HTTPD_CONNS

extern struct netif gnetif;

typedef enum { NUMBER, BOOLEAN, ADDRESS, PORT, SOURCE, TRANSPORT } field_type_t;
typedef enum { DMX_CONFIG, NET_CONFIG, ALL_CONFIG, RELAY_MODE, RELAY_OUTPUT } config_group_t;
typedef struct
{
    const char *name;
    field_type_t type;
} web_field_t;

/* Sono esposti solo i parametri CFG, mai identità o policy di provisioning. */
static const web_field_t fields[CFG_PARAMETER_COUNT] =
{
    [CFG_DMX_ADDRESS] = {"dmxAddress", NUMBER},
    [CFG_DMX_PORT_MODE] = {"portMode", PORT},
    [CFG_SOURCE_MODE] = {"sourceMode", SOURCE},
    [CFG_ARTNET_UNIVERSE] = {"artnetUniverse", NUMBER},
    [CFG_SACN_UNIVERSE] = {"sacnUniverse", NUMBER},
    [CFG_SACN_TRANSPORT] = {"sacnTransport", TRANSPORT},
    [CFG_SACN_PRIORITY] = {"sacnMinPriority", NUMBER},
    [CFG_AUTO_PRIORITY] = {"autoPriority", NUMBER},
    [CFG_DISPLAY_AUTO_OFF] = {"displayAutoOff", BOOLEAN},
    [CFG_OFF_TIME] = {"relayOffTime", NUMBER},
    [CFG_USE_DHCP] = {"dhcp", BOOLEAN},
    [CFG_IP] = {"ip", ADDRESS},
    [CFG_MASK] = {"netmask", ADDRESS},
    [CFG_GATEWAY] = {"gateway", ADDRESS},
    [CFG_DNS1] = {"dns1", ADDRESS},
    [CFG_DNS2] = {"dns2", ADDRESS}
};
static const char *const ports[] = {"in", "artnet", "sacn"};
static const char *const sources[] = {"dmx", "artnet", "sacn", "auto"};
static const char *const transports[] = {"multicast", "unicast"};
static const char *const groups[] = {"configuration", "network"};
static const char *const monitor_uri[] =
{
    "/api/monitor-dmx.json", "/api/monitor-artnet.json",
    "/api/monitor-sacn.json", "/api/monitor-active.json"
};
static const char *const saved_uri[] = {"/api/dmx-saved.json", "/api/network-saved.json"};

enum { POST_EMPTY, POST_RECEIVING, POST_QUEUED };
static struct
{
    void *connection;
    uint32_t candidate[CFG_PARAMETER_COUNT];
    uint32_t requested_at, mask;
    uint32_t relay_revision;
    uint16_t length, expected;
    uint8_t phase;
    uint8_t relay_index;
    bool relay_on;
    config_group_t group;
    char body[WEB_BODY_MAX + 1u];
} post;
static char last_save[180] = "web stage=none";
static void RecordSave(unsigned code, int rc, const char *detail);
static bool network_hold;
static uint32_t network_changed_at;

typedef struct
{
    bool busy;
    char data[WEB_RESPONSE_MAX];
} response_slot_t;

typedef struct
{
    char *start;
    size_t used, capacity;
    bool failed;
} json_writer_t;

static response_slot_t responses[WEB_RESPONSE_SLOTS];

static const char *Bool(bool value)
{
    return value ? "true" : "false";
}

static void Append(json_writer_t *out, const char *format, ...)
{
    if (out->failed) return;
    va_list args;
    va_start(args, format);
    int len = vsnprintf(out->start + out->used, out->capacity - out->used, format, args);
    va_end(args);
    if (len < 0 || (size_t)len >= out->capacity - out->used) out->failed = true;
    else out->used += (size_t)len;
}

static void Address(json_writer_t *out, uint32_t value)
{
    uint32_t ip = lwip_ntohl(value);
    Append(out, "\"%u.%u.%u.%u\"", (unsigned)(ip >> 24), (unsigned)((ip >> 16) & 255u),
           (unsigned)((ip >> 8) & 255u), (unsigned)(ip & 255u));
}

static const char *const *Options(field_type_t type, unsigned *count)
{
    switch (type)
    {
        case PORT: *count = 3; return ports;
        case SOURCE: *count = 4; return sources;
        case TRANSPORT: *count = 2; return transports;
        default: *count = 0; return NULL;
    }
}

static void ConfigGroup(json_writer_t *out, config_group_t group)
{
    unsigned first = group == DMX_CONFIG ? 0u : CFG_USE_DHCP;
    unsigned end = group == DMX_CONFIG ? CFG_USE_DHCP : CFG_PARAMETER_COUNT;
    Append(out, "\"%s\":{", groups[group]);
    for (unsigned i = first; i < end; ++i)
    {
        uint32_t value = 0;
        (void)CFG_GetValue((cfg_parameter_t)i, &value);
        Append(out, "%s\"%s\":", i == first ? "" : ",", fields[i].name);
        field_type_t type = fields[i].type;
        unsigned count;
        const char *const *names = Options(type, &count);
        if (type == BOOLEAN) Append(out, "%s", Bool(value != 0));
        else if (type == ADDRESS) Address(out, value);
        else if (type == NUMBER) Append(out, "%lu", (unsigned long)value);
        else if (value < count) Append(out, "\"%s\"", names[value]);
        else Append(out, "null");
    }
    Append(out, "}");
}

static int ActiveSource(void)
{
    uint8_t selected = dmx_port_mode == DMX_PORT_ARTNET_NODE ? 1u :
                       dmx_port_mode == DMX_PORT_SACN_NODE ? 2u : dmx_mode;
    uint8_t source = selected == 3u ? active_proto : selected;
    const uint8_t *data;
    return source < 3u && Relay_GetSource(source, &data) ? source : -1;
}

static void SourceName(json_writer_t *out, int source)
{
    if (source >= 0) Append(out, "\"%s\"", sources[source]);
    else Append(out, "null");
}

static void Universe(json_writer_t *out, int source)
{
    if (source == 1) Append(out, "%u", artnet_universe);
    else if (source == 2) Append(out, "%u", sacn_universe);
    else Append(out, "null");
}

static void CurrentNetwork(json_writer_t *out)
{
    if (!netif_is_link_up(&gnetif) || ip4_addr_isany_val(*netif_ip4_addr(&gnetif)))
    {
        Append(out, "null");
        return;
    }
    Append(out, "{\"dhcp\":%s,\"ip\":", Bool(dhcp_supplied_address(&gnetif) != 0));
    Address(out, netif_ip4_addr(&gnetif)->addr);
    Append(out, ",\"netmask\":");
    Address(out, netif_ip4_netmask(&gnetif)->addr);
    Append(out, ",\"gateway\":");
    Address(out, netif_ip4_gw(&gnetif)->addr);
    for (unsigned i = 0; i < 2u; ++i)
    {
        Append(out, ",\"dns%u\":", i + 1u);
        const ip_addr_t *dns = dns_getserver((u8_t)i);
        if (IP_IS_V4(dns) && !ip_addr_isany(dns)) Address(out, ip_2_ip4(dns)->addr);
        else Append(out, "null");
    }
    Append(out, "}");
}

static void Status(json_writer_t *out)
{
    const brand_info_t *identity = Brand_Current();
    rdm_diagnostics_t rdm;
    RDM_GetDiagnostics(&rdm);
    Append(out, "{\"connection\":\"online\",\"device\":{\"brand\":\"%s\",\"model\":\"%s\","
           "\"firmware\":\"%s\",\"manufacturerId\":\"0x%04X\",\"modelId\":\"0x%04X\",\"uid\":",
           identity->manufacturer, identity->model, FW_VERSION_STR, BRAND_ESTA_MANUFACTURER_ID, ADSW_RDM_MODEL_ID);
    if (rdm.enabled)
        Append(out, "\"%02X%02X:%02X%02X%02X%02X\"", rdm.uid[0], rdm.uid[1], rdm.uid[2], rdm.uid[3], rdm.uid[4], rdm.uid[5]);
    else Append(out, "null");
    const uint8_t *mac = gnetif.hwaddr;
    if (gnetif.hwaddr_len == 6u)
        Append(out, ",\"mac\":\"%02X:%02X:%02X:%02X:%02X:%02X\"", mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
    else Append(out, ",\"mac\":null");
    Append(out, "},\"runtime\":{\"portMode\":");
    if (dmx_port_mode < 3u) Append(out, "\"%s\"", ports[dmx_port_mode]);
    else Append(out, "null");
    Append(out, ",\"dmxAddress\":%u,\"activeSource\":", dmx_address);
    SourceName(out, ActiveSource());
    Append(out, ",\"relayEnableCommand\":%s,\"relayManualMode\":%s,\"relayRevision\":%lu,"
           "\"panel\":{\"dmx\":\"%s\",\"net\":\"%s\"},\"relays\":[",
           Bool(Relay_EnableCommandActive()), Bool(Relay_ManualActive()), (unsigned long)Relay_ManualRevision(),
           dmx_timeout ? "blink" : "off", NET_LED_State());
    uint16_t unknown = 0;
    uint32_t irq = __get_PRIMASK();
    __disable_irq();
    uint16_t relays = Relay_GetOnMask();
    for (unsigned i = 0; i < N_RLY; ++i)
        if (rlyStatus[i] == ST_UNKN) unknown |= (uint16_t)(1u << i);
    __set_PRIMASK(irq);
    for (unsigned i = 0; i < N_RLY; ++i)
        Append(out, "%s%s", i ? "," : "", unknown & (1u << i) ? "null" : Bool((relays & (1u << i)) != 0));
    uint8_t inputs = GPIO_DigitalInputsActiveMask();
    Append(out, "],\"inputs\":[%s,%s,%s,%s],\"ethernet\":[",
           Bool(inputs & 1u), Bool(inputs & 2u), Bool(inputs & 4u), Bool(inputs & 8u));
    LAN9303_PortDiagnostics ethernet[2];
    LAN9303_ReadPortDiagnostics(ethernet);
    for (unsigned i = 0; i < 2u; ++i)
    {
        const LAN9303_PortDiagnostics *port = &ethernet[i];
        Append(out, "%s{\"port\":%u,\"link\":%s,\"activityCount\":", i ? "," : "", i + 1u,
               port->link_valid ? Bool(port->link_up) : "null");
        if (port->activity_valid) Append(out, "%lu", (unsigned long)port->activity_count);
        else Append(out, "null");
        Append(out, ",\"speedMbps\":null}");
    }
    Append(out, "],\"network\":");
    CurrentNetwork(out);
    Append(out, "},\"diagnostics\":{\"sources\":{");
    for (int i = 0; i < 3; ++i)
    {
        const uint8_t *slots;
        bool receiving = Relay_GetSource((uint8_t)i, &slots) != 0;
        Append(out, "%s\"%s\":{\"state\":\"%s\",\"universe\":",
               i ? "," : "", sources[i], receiving ? "receiving" : "inactive");
        Universe(out, i);
        Append(out, "}");
    }
    Append(out, "},\"rdm\":{\"enabled\":%s,\"validRequests\":%lu,\"lateRequests\":%lu,"
           "\"badPackets\":%lu,\"busyRequests\":%lu}}}", Bool(rdm.enabled),
           (unsigned long)rdm.valid, (unsigned long)rdm.late, (unsigned long)rdm.malformed, (unsigned long)rdm.busy);
}

static void Monitor(json_writer_t *out, int source)
{
    if (source == 3) source = ActiveSource();
    const uint8_t *slots = NULL;
    uint16_t count = source < 0 ? 0u : Relay_GetSource((uint8_t)source, &slots);
    Append(out, "{\"source\":");
    SourceName(out, source);
    Append(out, ",\"state\":\"%s\",\"universe\":", count ? "receiving" : "inactive");
    Universe(out, source);
    Append(out, ",\"slots\":[");
    /* Frame main-only stabile durante il callback, nessuna sezione critica sui 512 slot. */
    for (unsigned i = 0; i < count && i < 512u; ++i)
    {
        if (out->failed || out->capacity - out->used < 5u)
        {
            out->failed = true;
            return;
        }
        char *next = out->start + out->used;
        unsigned value = slots[i];
        if (i) *next++ = ',';
        if (value >= 100u) *next++ = (char)('0' + value / 100u);
        if (value >= 10u) *next++ = (char)('0' + (value / 10u) % 10u);
        *next++ = (char)('0' + value % 10u);
        out->used = (size_t)(next - out->start);
    }
    Append(out, "]}");
}

#define WEB_JSON_HEADER "Content-Type: application/json\r\nCache-Control: no-store\r\n" \
                        "Connection: close\r\nX-Content-Type-Options: nosniff\r\n"
#define WEB_ERROR(status, reason) "HTTP/1.0 " status "\r\n" WEB_JSON_HEADER "\r\n{\"error\":\"" reason "\"}"
static const char bad_request[] = WEB_ERROR("400 Bad Request", "invalid_request");
static const char not_found[] = WEB_ERROR("404 Not Found", "not_found");
static const char too_large[] = WEB_ERROR("413 Payload Too Large", "payload_too_large");
static const char unsupported[] = WEB_ERROR("501 Not Implemented", "unsupported_method");
static const char busy[] = WEB_ERROR("503 Service Unavailable", "busy");
static const char eeprom_error[] = WEB_ERROR("500 Internal Server Error", "eeprom_error");
static const char format_error[] = WEB_ERROR("500 Internal Server Error", "response_error");
static const char relay_stale[] = WEB_ERROR("409 Conflict", "relay_state_changed");
static const char relay_automatic[] = WEB_ERROR("409 Conflict", "relay_not_manual");
static const char relay_pulse[] = WEB_ERROR("409 Conflict", "relay_in_progress");
static const char relay_unavailable[] = WEB_ERROR("503 Service Unavailable", "relay_unavailable");
static const char relay_error[] = WEB_ERROR("500 Internal Server Error", "relay_error");
static const char relay_accepted[] = "HTTP/1.0 200 OK\r\n" WEB_JSON_HEADER "\r\n{\"accepted\":true}";

static int File(struct fs_file *file, const char *data, response_slot_t *slot)
{
    memset(file, 0, sizeof *file);
    file->data = data;
    file->index = file->len = (int)strlen(data);
    file->flags = FS_FILE_FLAGS_HEADER_INCLUDED;
    file->pextension = slot;
    return 1;
}

int fs_open_custom(struct fs_file *file, const char *uri)
{
    if (!strcmp(uri, "/400.html")) return File(file, bad_request, NULL);
    if (!strcmp(uri, "/404.html")) return File(file, not_found, NULL);
    if (!strcmp(uri, "/413.json")) return File(file, too_large, NULL);
    if (!strcmp(uri, "/501.html")) return File(file, unsupported, NULL);
    if (!strcmp(uri, "/503.json")) return File(file, busy, NULL);
    if (!strcmp(uri, "/500.json")) return File(file, eeprom_error, NULL);
    if (!strcmp(uri, "/relay-ack.json")) return File(file, relay_accepted, NULL);
    if (!strcmp(uri, "/relay-409.json")) return File(file, relay_stale, NULL);
    if (!strcmp(uri, "/relay-auto.json")) return File(file, relay_automatic, NULL);
    if (!strcmp(uri, "/relay-pulse.json")) return File(file, relay_pulse, NULL);
    if (!strcmp(uri, "/relay-503.json")) return File(file, relay_unavailable, NULL);
    if (!strcmp(uri, "/relay-500.json")) return File(file, relay_error, NULL);
    bool status = !strcmp(uri, "/api/status.json");
    int group = !strcmp(uri, "/api/config.json") ? ALL_CONFIG : -1;
    int source = -1;
    for (unsigned i = 0; i < 2u; ++i)
        if (!strcmp(uri, saved_uri[i])) group = (int)i;
    for (unsigned i = 0; i < 4u; ++i)
        if (!strcmp(uri, monitor_uri[i])) source = (int)i;
    if (!status && group < 0 && source < 0) return 0;

    response_slot_t *slot = NULL;
    for (unsigned i = 0; i < WEB_RESPONSE_SLOTS; ++i)
        if (!responses[i].busy)
        {
            slot = &responses[i];
            break;
        }
    if (!slot) return File(file, busy, NULL);
    char header[160];
    json_writer_t out = {slot->data + sizeof header, 0u, sizeof slot->data - sizeof header, false};
    if (status) Status(&out);
    else if (source >= 0) Monitor(&out, source);
    else
    {
        Append(&out, "{");
        if (group != NET_CONFIG) ConfigGroup(&out, DMX_CONFIG);
        if (group == ALL_CONFIG) Append(&out, ",");
        if (group != DMX_CONFIG) ConfigGroup(&out, NET_CONFIG);
        Append(&out, "}");
    }
    if (out.failed) return File(file, format_error, NULL);
    int len = snprintf(header, sizeof header, "HTTP/1.0 200 OK\r\n" WEB_JSON_HEADER "Content-Length: %u\r\n\r\n",
                       (unsigned)out.used);
    if (len < 0 || (size_t)len >= sizeof header) return File(file, format_error, NULL);
    memmove(slot->data + len, out.start, out.used + 1u);
    memcpy(slot->data, header, (size_t)len);
    slot->busy = true;
    return File(file, slot->data, slot);
}

void fs_close_custom(struct fs_file *file)
{
    response_slot_t *slot = file->pextension;
    if (slot) slot->busy = false;
}

static const char *MonitorCgi(int index, int count, char *names[], char *values[])
{
    (void)index;
    if (count == 0) return monitor_uri[3];
    if (count != 1 || !values[0] || strcmp(names[0], "source")) return "/400.html";
    if (!strcmp(values[0], "active")) return monitor_uri[3];
    for (unsigned i = 0; i < 3u; ++i)
        if (!strcmp(values[0], sources[i])) return monitor_uri[i];
    return "/400.html";
}

static bool HeaderEquals(const char *start, size_t length, const char *expected)
{
    return strlen(expected) == length && lwip_strnicmp(start, expected, length) == 0;
}

/* Delimitazione HTTPD prima del trasferimento pbuf: un Content-Length, JSON,
   nessun Transfer-Encoding. Controllo bounded, incluse richieste frammentate. */
int WebServer_PostLength(const char *headers, size_t length)
{
    if (length > 1536u || length < 10u || memchr(headers, 0, length) ||
        (memcmp(headers, "HTTP/1.1\r\n", 10u) && memcmp(headers, "HTTP/1.0\r\n", 10u))) return -1;
    const char *end = headers + length;
    int content_length = -1;
    bool json = false;
    for (const char *p = headers + 10; p < end;)
    {
        const char *line = memchr(p, '\r', (size_t)(end - p));
        if (!line || line + 1 >= end || line[1] != '\n' || p == line ||
            *p == ' ' || *p == '\t') return -1;
        const char *colon = memchr(p, ':', (size_t)(line - p));
        if (!colon) return -1;
        const char *value = colon + 1;
        while (value < line && (*value == ' ' || *value == '\t')) ++value;
        const char *tail = line;
        while (tail > value && (tail[-1] == ' ' || tail[-1] == '\t')) --tail;
        if (HeaderEquals(p, (size_t)(colon - p), "Content-Length"))
        {
            if (content_length >= 0 || value == tail) return -1;
            content_length = 0;
            while (value < tail)
            {
                if (*value < '0' || *value > '9') return -1;
                if (content_length <= (int)WEB_BODY_MAX)
                    content_length = content_length * 10 + (*value - '0');
                ++value;
            }
        }
        else if (HeaderEquals(p, (size_t)(colon - p), "Content-Type"))
        {
            if (json || !HeaderEquals(value, (size_t)(tail - value), "application/json")) return -1;
            json = true;
        }
        else if (HeaderEquals(p, (size_t)(colon - p), "Transfer-Encoding")) return -1;
        else if (HeaderEquals(p, (size_t)(colon - p), "Sec-Fetch-Site") &&
                 !HeaderEquals(value, (size_t)(tail - value), "same-origin")) return -1;
        p = line + 2;
    }
    return json ? content_length : -1;
}

static void Space(const char **p)
{
    while (**p == ' ' || **p == '\t' || **p == '\r' || **p == '\n') ++*p;
}

static bool Delimiter(const char **p, char value)
{
    Space(p);
    if (**p != value) return false;
    ++*p;
    return true;
}

/* Strings schema ristrette a chiavi, enum e IPv4 ASCII. */
static bool Token(const char **p, const char **start, size_t *length)
{
    if (!Delimiter(p, '"')) return false;
    *start = *p;
    while ((unsigned char)**p >= 0x20u && **p != '\\' && **p != '"') ++*p;
    if (**p != '"') return false;
    *length = (size_t)(*p - *start);
    ++*p;
    return true;
}

static bool Unsigned(const char **p, const char *limit, uint32_t *value)
{
    const char *cursor = *p;
    if (cursor == limit || *cursor < '0' || *cursor > '9') return false;
    uint32_t result = 0;
    bool leading_zero = *cursor == '0';
    while (cursor != limit && *cursor >= '0' && *cursor <= '9')
    {
        unsigned digit = (unsigned)(*cursor - '0');
        if ((leading_zero && cursor != *p) || result > (UINT32_MAX - digit) / 10u) return false;
        result = result * 10u + digit;
        ++cursor;
    }
    *value = result;
    *p = cursor;
    return true;
}

static bool Value(const char **p, field_type_t type, uint32_t *value)
{
    Space(p);
    if (type == NUMBER) return Unsigned(p, NULL, value);
    if (type == BOOLEAN)
    {
        if (!strncmp(*p, "true", 4u)) { *value = 1u; *p += 4; return true; }
        if (!strncmp(*p, "false", 5u)) { *value = 0u; *p += 5; return true; }
        return false;
    }
    const char *text;
    size_t length;
    if (!Token(p, &text, &length)) return false;
    if (type == ADDRESS)
    {
        uint32_t address = 0u;
        const char *end = text + length;
        for (unsigned i = 0; i < 4u; ++i)
        {
            uint32_t byte;
            if (!Unsigned(&text, end, &byte) || byte > 255u) return false;
            address = (address << 8) | byte;
            if (i != 3u && (text == end || *text++ != '.')) return false;
        }
        if (text != end) return false;
        *value = lwip_htonl(address);
        return true;
    }
    unsigned count;
    const char *const *names = Options(type, &count);
    for (unsigned i = 0; i < count; ++i)
        if (strlen(names[i]) == length && !memcmp(text, names[i], length))
        {
            *value = i;
            return true;
        }
    return false;
}

static bool ParsePatch(const char *p, config_group_t group, uint32_t values[], uint32_t *mask)
{
    uint32_t seen = 0u;
    if (!Delimiter(&p, '{')) return false;
    do
    {
        const char *key;
        size_t length;
        if (!Token(&p, &key, &length) || !Delimiter(&p, ':')) return false;
        unsigned index = group == DMX_CONFIG ? 0u : CFG_USE_DHCP;
        unsigned end = group == DMX_CONFIG ? CFG_USE_DHCP : CFG_PARAMETER_COUNT;
        for (; index < end; ++index)
            if (strlen(fields[index].name) == length && !memcmp(key, fields[index].name, length)) break;
        if (index == end || (seen & (1u << index)) || !Value(&p, fields[index].type, &values[index]) ||
            !CFG_ValidateValue((cfg_parameter_t)index, values[index])) return false;
        seen |= 1u << index;
    } while (Delimiter(&p, ','));
    if (!Delimiter(&p, '}')) return false;
    Space(&p);
    if (*p) return false;
    *mask = seen;
    return true;
}

static bool ParseRelay(const char *p, config_group_t group)
{
    unsigned seen = 0u;
    if (!Delimiter(&p, '{')) return false;
    do
    {
        const char *key;
        size_t length;
        uint32_t value;
        if (!Token(&p, &key, &length) || !Delimiter(&p, ':')) return false;
        if (length == 8u && !memcmp(key, "revision", 8u))
        {
            if ((seen & 1u) || !Value(&p, NUMBER, &post.relay_revision)) return false;
            seen |= 1u;
        }
        else if ((group == RELAY_MODE && length == 7u && !memcmp(key, "enabled", 7u)) ||
                 (group == RELAY_OUTPUT && length == 2u && !memcmp(key, "on", 2u)))
        {
            if ((seen & 2u) || !Value(&p, BOOLEAN, &value)) return false;
            post.relay_on = value != 0u;
            seen |= 2u;
        }
        else if (group == RELAY_OUTPUT && length == 5u && !memcmp(key, "index", 5u))
        {
            if ((seen & 4u) || !Value(&p, NUMBER, &value) || value < 1u || value > N_RLY)
                return false;
            post.relay_index = (uint8_t)(value - 1u);
            seen |= 4u;
        }
        else return false;
    } while (Delimiter(&p, ','));
    if (!Delimiter(&p, '}')) return false;
    Space(&p);
    return !*p && seen == (group == RELAY_MODE ? 3u : 7u);
}

static void Uri(char *out, u16_t capacity, const char *uri)
{
    if (capacity) snprintf(out, capacity, "%s", uri);
}

err_t httpd_post_begin(void *connection, const char *uri, const char *headers,
                       u16_t header_len, int content_len, char *response_uri,
                       u16_t capacity, u8_t *auto_wnd)
{
    (void)headers;
    (void)header_len;
    *auto_wnd = 1u;
    config_group_t group;
    if (!strcmp(uri, "/api/config/dmx")) group = DMX_CONFIG;
    else if (!strcmp(uri, "/api/config/network")) group = NET_CONFIG;
    else if (!strcmp(uri, "/api/relay/manual")) group = RELAY_MODE;
    else if (!strcmp(uri, "/api/relay/output")) group = RELAY_OUTPUT;
    else
    {
        Uri(response_uri, capacity, "/404.html");
        return ERR_VAL;
    }
    int limit = group >= RELAY_MODE ? WEB_RELAY_BODY_MAX : WEB_BODY_MAX;
    if (content_len <= 0 || content_len > limit)
    {
        Uri(response_uri, capacity, content_len > limit ? "/413.json" : "/400.html");
        return ERR_VAL;
    }
    if (post.phase != POST_EMPTY)
    {
        Uri(response_uri, capacity, "/503.json");
        return ERR_VAL;
    }
    post.phase = POST_RECEIVING;
    post.connection = connection;
    post.expected = (uint16_t)content_len;
    post.length = 0u;
    post.mask = 0u;
    post.group = group;
    return ERR_OK;
}

err_t httpd_post_receive_data(void *connection, struct pbuf *p)
{
    err_t result = ERR_VAL;
    if (post.connection == connection && post.phase == POST_RECEIVING)
    {
        if (p->tot_len <= post.expected - post.length)
        {
            uint16_t copied = pbuf_copy_partial(p, post.body + post.length, p->tot_len, 0);
            if (copied == p->tot_len)
            {
                post.length += copied;
                result = ERR_OK;
            }
        }
        if (result != ERR_OK) post.length = 0u;
    }
    pbuf_free(p);
    return result;
}

void httpd_post_finished(void *connection, char *response_uri, u16_t capacity)
{
    Uri(response_uri, capacity, "/400.html");
    if (post.connection != connection || post.phase != POST_RECEIVING) return;
    if (post.length == post.expected && !memchr(post.body, 0, post.length))
    {
        post.body[post.length] = 0;
        bool valid = post.group >= RELAY_MODE ? ParseRelay(post.body, post.group) :
                     ParsePatch(post.body, post.group, post.candidate, &post.mask);
        if (valid)
        {
            post.phase = POST_QUEUED;
            post.requested_at = HAL_GetTick();
            return;
        }
    }
    if (post.group < RELAY_MODE) RecordSave(400u, -1, "stage=body");
    WebServer_PostClosed(connection);
}

bool WebServer_PostDeferred(const void *connection)
{
    return post.phase == POST_QUEUED && post.connection == connection;
}

void WebServer_PostClosed(const void *connection)
{
    if (post.connection != connection) return;
    post.phase = POST_EMPTY;
    post.connection = NULL;
}

bool WebServer_HoldNetworkApply(void)
{
    if (network_hold && HAL_GetTick() - network_changed_at >= 500u) network_hold = false;
    return network_hold;
}

void WebServer_FormatDiagnostics(char *out, size_t capacity)
{
    snprintf(out, capacity, "%s\r\n", last_save);
}

static void RecordSave(unsigned code, int rc, const char *detail)
{
    int source = post.mask & (1u << CFG_SOURCE_MODE) ? (int)post.candidate[CFG_SOURCE_MODE] : -1;
    int port = post.mask & (1u << CFG_DMX_PORT_MODE) ? (int)post.candidate[CFG_DMX_PORT_MODE] : -1;
    snprintf(last_save, sizeof last_save, "web http=%u rc=%d mask=%04lX source=%d port=%d %s",
             code, rc, (unsigned long)post.mask, source, port, detail);
}

static const char *Commit(void)
{
    const config_group_t group = post.group;
    uint32_t changed = 0u;
    for (unsigned i = 0; i < CFG_PARAMETER_COUNT; ++i)
    {
        uint32_t current;
        if (!CFG_GetValue((cfg_parameter_t)i, &current))
        {
            RecordSave(500u, -1, "stage=cfg");
            return "/500.json";
        }
        if (post.mask & (1u << i))
        {
            if (current != post.candidate[i]) changed |= 1u << i;
        }
        else post.candidate[i] = current;
    }
    if (group == NET_CONFIG && !post.candidate[CFG_USE_DHCP] &&
        (!post.candidate[CFG_IP] || !post.candidate[CFG_MASK] ||
         post.candidate[CFG_MASK] == UINT32_MAX ||
         !CFG_ValidateValue(CFG_IP, post.candidate[CFG_IP]) ||
         !CFG_ValidateValue(CFG_MASK, post.candidate[CFG_MASK])))
    {
        RecordSave(400u, -1, "stage=static-config");
        return "/400.html";
    }
    /* Anche una patch identica in RAM verifica i byte richiesti in EEPROM. */
    HAL_StatusTypeDef saved = EE_SaveConfigCandidate(post.candidate, post.mask);
    char detail[80];
    EE_FormatCandidateDiagnostics(detail, sizeof detail);
    RecordSave(saved == HAL_OK ? 200u : saved == HAL_BUSY ? 503u : 500u, (int)saved, detail);
    if (saved == HAL_BUSY) return "/503.json";
    if (saved != HAL_OK) return "/500.json";
    if (changed)
    {
        for (unsigned i = 0; i < CFG_PARAMETER_COUNT; ++i)
            if (changed & (1u << i)) (void)CFG_SetValue((cfg_parameter_t)i, post.candidate[i]);
        if (group == NET_CONFIG)
        {
            network_hold = true;
            network_changed_at = HAL_GetTick();
        }
        NET_ScheduleApply();
    }
    return saved_uri[group];
}

static const char *CommitRelay(void)
{
    bool manual = Relay_ManualActive();
    bool stale = post.relay_revision != Relay_ManualRevision();
    if (post.group == RELAY_MODE)
    {
        if (manual == post.relay_on) return "/relay-ack.json";
        if (stale) return "/relay-409.json";
        if (post.relay_on)
        {
            if (UI_ConfigActive()) return "/503.json";
            if (!Relay_EnableCommandActive()) return "/relay-503.json";
            Relay_ManualEnter();
        }
        else Relay_ManualExit();
        return "/relay-ack.json";
    }
    if (!manual) return "/relay-auto.json";
    if (!Relay_EnableCommandActive()) return "/relay-503.json";
    bool on = (Relay_GetOnMask() & (1u << post.relay_index)) != 0u;
    if (stale && on != post.relay_on) return "/relay-409.json";
    switch (Relay_ManualSetOutput(post.relay_index, post.relay_on))
    {
        case RELAY_MANUAL_OK: return "/relay-ack.json";
        case RELAY_MANUAL_UNAVAILABLE: return "/relay-503.json";
        case RELAY_MANUAL_BUSY: return "/relay-pulse.json";
        default: return "/relay-500.json";
    }
}

void WebServer_Service(void)
{
    uint32_t now = HAL_GetTick();
    bool serial_busy = DMX512_BusBusy();
    if (post.phase == POST_QUEUED)
    {
        if (post.group >= RELAY_MODE)
        {
            /* Solo RAM e funzioni main del driver. Nessuna attesa I2C/seriale. */
            const char *uri = CommitRelay();
            void *connection = post.connection;
            WebServer_PostClosed(connection);
            httpd_adsw_reply(connection, uri);
            return;
        }
        bool ready = !serial_busy && !UI_ConfigActive() && !RDM_SavePending() && !ee_nfc_bus_reserved;
        if (ready || now - post.requested_at >= 1200u)
        {
            if (!ready)
            {
                char detail[80];
                snprintf(detail, sizeof detail, "stage=wait serial=%u panel=%u rdm=%u i2c=%u",
                         serial_busy, UI_ConfigActive(), RDM_SavePending(), ee_nfc_bus_reserved);
                RecordSave(503u, -1, detail);
            }
            const char *uri = ready ? Commit() : "/503.json";
            void *connection = post.connection;
            WebServer_PostClosed(connection);
            httpd_adsw_reply(connection, uri);
        }
        return;
    }
    if (!serial_busy) LAN9303_DiagnosticsService();
}

void WebServer_Init(void)
{
    static const tCGI monitor_cgi[] = {{"/api/monitor.json", MonitorCgi}};
    http_set_cgi_handlers(monitor_cgi, LWIP_ARRAYSIZE(monitor_cgi));
    httpd_init();
}
