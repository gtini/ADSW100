const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const test = require("node:test");
const { runInNewContext } = require("node:vm");

const sandbox = { window: {}, AbortController, setTimeout, clearTimeout };
runInNewContext(readFileSync(join(__dirname, "../http.js"), "utf8"), sandbox);
const { createAdapter, ipv4 } = sandbox.window.ADSWData;
const reply = (data, status = 200) => ({ ok: status === 200, status, json: async () => data });
const dmx = {
    dmxAddress: 1, portMode: "in", sourceMode: "auto", autoPriority: 0, artnetUniverse: 0,
    sacnUniverse: 1, sacnTransport: "multicast", sacnMinPriority: 0, displayAutoOff: true, relayOffTime: 2
};
const network = {
    dhcp: true, ip: "0.0.0.0", netmask: "0.0.0.0", gateway: "0.0.0.0", dns1: "0.0.0.0", dns2: "0.0.0.0"
};

test("Comandi relè espliciti e conferma con un nuovo snapshot", async () =>
{
    const runtime = {
        relayManualMode: false, relayEnableCommand: true,
        relayRevision: 0, relays: Array(12).fill(false)
    };
    let responseMode;
    const request = async (path, options) =>
    {
        if (path === "/api/status.json")
        {
            assert.equal(options.headers, undefined);
            if (responseMode === "offline") throw new Error("offline");
            return reply({ runtime });
        }
        assert.equal(options.method, "POST");
        assert.deepEqual(Object.entries(options.headers), [["Content-Type", "application/json"]]);
        const body = JSON.parse(options.body);
        if (responseMode === "stale") return reply({ error: "relay_state_changed" }, 409);
        if (responseMode === "denied") return reply(null, 403);
        if (responseMode === "offline") throw new Error("offline");
        if (responseMode === "mismatch") return reply({ accepted: true });
        if (path === "/api/relay/manual")
        {
            assert.deepEqual(body, { enabled: body.enabled, revision: runtime.relayRevision });
            runtime.relayManualMode = body.enabled;
        }
        else
        {
            assert.equal(path, "/api/relay/output");
            assert.deepEqual(body, { index: body.index, on: body.on, revision: runtime.relayRevision });
            runtime.relays[body.index - 1] = body.on;
        }
        runtime.relayRevision++;
        return reply({ accepted: true });
    };
    const adapter = createAdapter(request);
    await adapter.pollStatus();
    assert.equal(adapter.readStatus().runtime.relayManualMode, false);
    assert.equal((await adapter.commandRelay(0, true, 0)).verified, true);
    const secondClient = createAdapter(request);
    await secondClient.pollStatus();
    assert.equal(secondClient.readStatus().runtime.relayManualMode, true);
    for (let i = 1; i <= 12; i++)
    {
        for (const on of [true, false])
        {
            assert.equal((await adapter.commandRelay(i, on, runtime.relayRevision)).verified, true);
            assert.equal(adapter.readStatus().runtime.relays[i - 1], on);
        }
    }
    responseMode = "mismatch";
    assert.equal((await adapter.commandRelay(1, true, runtime.relayRevision)).verified, false);
    responseMode = "stale";
    assert.equal((await adapter.commandRelay(1, true, 0)).error, "relay_state_changed");
    responseMode = "denied";
    assert.equal((await adapter.commandRelay(1, true, runtime.relayRevision)).verified, false);
    responseMode = "offline";
    assert.equal((await adapter.commandRelay(1, true, runtime.relayRevision)).verified, false);
    assert.equal(adapter.readStatus().connection, "offline");
    assert.equal(adapter.readStatus().runtime.relayManualMode, null);
    responseMode = undefined;
    assert.equal((await adapter.commandRelay(0, false, runtime.relayRevision)).verified, true);
    await secondClient.pollStatus();
    assert.equal(secondClient.readStatus().runtime.relayManualMode, false);
});

test("Uno snapshot avviato prima del comando non annulla lo stato verificato", async () =>
{
    let resolveOld;
    let reads = 0;
    const adapter = createAdapter(async path =>
    {
        if (path === "/api/relay/manual") return reply({ accepted: true });
        if (++reads === 1) return new Promise(resolve => { resolveOld = resolve; });
        return reply({ runtime: { relayManualMode: true, relayRevision: 1 } });
    });
    const inFlight = adapter.pollStatus();
    assert.equal((await adapter.commandRelay(0, true, 0)).verified, true);
    resolveOld(reply({ runtime: { relayManualMode: false, relayRevision: 0 } }));
    await inFlight;
    assert.equal(adapter.readStatus().runtime.relayManualMode, true);
});

test("Identità e letture reali provengono soltanto dallo snapshot HTTP", async () =>
{
    for (const [brand, model] of [["AXX-Systems", "NODIM01"], ["Videlio HMS", "ADSW100"], ["Generic", "NODIM01"]])
    {
        const adapter = createAdapter(async path =>
        {
            assert.equal(path, "/api/status.json");
            return reply({
                device: { brand, model }, runtime: {
                    inputs: [true, false, true, false],
                    relays: Array.from({ length: 12 }, (_, index) => index % 2 === 0),
                    relayEnableCommand: true, panel: { dmx: "off", net: "on" }
                }
            });
        });
        assert.equal(adapter.readStatus().device, undefined);
        await adapter.pollStatus();
        const { device, runtime } = adapter.readStatus();
        assert.equal(device.brand, brand);
        assert.equal(device.model, model);
        assert.equal(runtime.panel.conn, "on");
        assert.deepEqual(Array.from(runtime.inputs), [true, false, true, false]);
        assert.equal(runtime.relays.length, 12);
        assert.equal(runtime.relays[11], false);
    }
});

test("LAN9303: baseline per porta, wrap uint32, link down e campione non valido", async () =>
{
    let ports;
    const adapter = createAdapter(async () => reply({ runtime: { ethernet: ports } }));
    const eth = () => adapter.readStatus().runtime.ethernet;
    ports = [{ port: 2, link: true, activityCount: 0xffffffff }, { port: 1, link: true, activityCount: 20 }];
    await adapter.pollStatus();
    assert.equal(eth()[1].activity, null);
    ports[0].activityCount = 0;
    await adapter.pollStatus();
    assert.equal(eth()[0].activity, false);
    assert.equal(eth()[1].activity, true);
    ports = [{ port: 1, link: false, activityCount: 21 }, { port: 2, link: true, activityCount: null }];
    await adapter.pollStatus();
    assert.equal(eth()[0].link, false);
    assert.equal(eth()[0].activity, null);
    assert.equal(eth()[1].activity, null);
});

test("404 diverso da offline, dati mancanti diversi da OFF", async () =>
{
    let online = true;
    const adapter = createAdapter(async () =>
    {
        if (!online) throw new TypeError("offline");
        return reply(null, 404);
    });
    await adapter.pollStatus();
    await adapter.pollConfig();
    assert.equal(adapter.readStatus().connection, "unavailable");
    assert.equal(adapter.readStatus().runtime.inputs[3], null);
    assert.equal(adapter.readConfig("network"), null);
    online = false;
    await adapter.pollStatus();
    assert.equal(adapter.readStatus().connection, "offline");
    assert.equal(adapter.readStatus().runtime.panel.net, "offline");
});

test("Monitor: indirizzo, frame corto, livelli zero e valori fuori range", async () =>
{
    const adapter = createAdapter(async path =>
    {
        assert.equal(path, "/api/monitor.json?source=artnet");
        return reply({ source: "artnet", state: "receiving", universe: 0, slots: [0, 255, 256, null] });
    });
    await adapter.pollMonitor("artnet");
    assert.equal(adapter.readMonitor("artnet").universe, 0);
    assert.deepEqual(Array.from(adapter.readMonitor("artnet").slots), [0, 255, null, null]);
    assert.equal(adapter.readMonitor("dmx").slots.length, 0);
});

test("POST limita i campi ai gruppi configurabili e richiede conferma canonica", async () =>
{
    const requests = [];
    const adapter = createAdapter(async (path, options) =>
    {
        requests.push(path);
        if (path === "/api/config.json") return reply({ configuration: dmx, network });
        if (path === "/api/config/network") return reply(null, 405);
        assert.equal(options.method, "POST");
        assert.deepEqual(JSON.parse(options.body), { dmxAddress: 512 });
        return reply({ configuration: { ...dmx, dmxAddress: 512 } });
    });
    await adapter.pollConfig();
    assert.equal(adapter.readConfig("network").netmask, "0.0.0.0");
    assert.equal((await adapter.saveConfig("configuration", { brand: 1 })).code, 400);
    assert.equal((await adapter.saveConfig("configuration", { menu_code: 1 })).code, 400);
    assert.equal((await adapter.saveConfig("configuration", { dmxAddress: 999 })).code, 400);
    assert.equal((await adapter.saveConfig("configuration", { dmxAddress: 512 })).saved.dmxAddress, 512);
    assert.equal((await adapter.saveConfig("network", { dhcp: false })).saved, null);
    assert.equal(adapter.readConfig("network").dhcp, true);
    assert.deepEqual(requests, ["/api/config.json", "/api/config/dmx", "/api/config/network"]);
});

test("Un GET precedente non sovrascrive la configurazione confermata", async () =>
{
    let finish;
    const adapter = createAdapter(path => path === "/api/config.json"
        ? new Promise(resolve => { finish = resolve; })
        : Promise.resolve(reply({ configuration: { ...dmx, dmxAddress: 512 } })));
    const poll = adapter.pollConfig();
    await adapter.saveConfig("configuration", { dmxAddress: 512 });
    finish(reply({ configuration: dmx, network }));
    await poll;
    assert.equal(adapter.readConfig("configuration").dmxAddress, 512);
});

test("Validazione indirizzi e maschere IPv4 statiche", () =>
{
    assert.equal(ipv4("192.0.2.008"), "192.0.2.8");
    assert.equal(ipv4("224.0.0.1"), null);
    assert.equal(ipv4("24", true), "255.255.255.0");
    assert.equal(ipv4("255.0.255.0", true), null);
    assert.equal(ipv4("32", true), null);
});

test("SYS riflette soltanto il comando RELAY_EN", async () =>
{
    let state = false;
    const adapter = createAdapter(async () =>
        reply({ runtime: { relayEnableCommand: state, panel: { conn: "on", dmx: "blink", net: "off" } } }));
    await adapter.pollStatus();
    assert.equal(adapter.readStatus().runtime.panel.conn, "off");
    state = undefined;
    await adapter.pollStatus();
    assert.equal(adapter.readStatus().runtime.panel.conn, "unknown");
    assert.equal(adapter.readStatus().runtime.panel.dmx, "blink");
    assert.equal(adapter.readStatus().runtime.panel.net, "off");
});
