"use strict";

window.ADSWData = (() =>
{
    const sources = { dmx: "DMX", artnet: "Art-Net", sacn: "sACN" };
    const portNames = { in: "IN", artnet: "Art-Net Node", sacn: "sACN Node" };
    const effectiveMode = ({ portMode, sourceMode }) => portMode === "in" ? sourceMode : portMode;
    const range = (count, make) => Array.from({ length: count }, (_, index) => make(index));

    function ipv4(value, mask = false)
    {
        const text = value.trim();
        if (mask && /^\d{1,2}$/.test(text))
        {
            const prefix = Number(text);
            if (prefix < 1 || prefix > 31) return null;
            const bits = (0xffffffff << (32 - prefix)) >>> 0;
            return range(4, index => (bits >>> (24 - 8 * index)) & 255).join(".");
        }
        const octets = text.split(".");
        if (octets.length !== 4 || octets.some(octet => !/^\d{1,3}$/.test(octet) || Number(octet) > 255))
            return null;
        const bytes = octets.map(Number);
        if (mask)
        {
            const inverse = ~bytes.reduce((number, byte) => (number << 8) | byte, 0) >>> 0;
            if (inverse === 0 || inverse === 0xffffffff || (inverse & (inverse + 1)) !== 0) return null;
        }
        else if (bytes.some(Boolean) && (bytes[0] === 0 || bytes[0] === 127 || bytes[0] >= 224))
        {
            return null;
        }
        return bytes.join(".");
    }

    const modes = Object.keys(sources);
    const sourceStates = ["receiving", "inactive", "timeout", "unknown", "offline"];
    const ledStates = ["on", "off", "blink", "unknown", "offline"];
    const integer = (value, from, to) => Number.isInteger(value) && value >= from && value <= to;
    const uint32 = value => integer(value, 0, 0xffffffff);
    const nullableBoolean = value => typeof value === "boolean" ? value : null;
    const choice = (value, options) => options.includes(value) ? value : null;
    const groups = {
        configuration: {
            path: "/api/config/dmx",
            validate: {
                dmxAddress: value => integer(value, 1, 512),
                portMode: value => Object.keys(portNames).includes(value),
                sourceMode: value => [...modes, "auto"].includes(value),
                autoPriority: value => integer(value, 0, 5),
                artnetUniverse: value => integer(value, 0, 32767),
                sacnUniverse: value => integer(value, 1, 63999),
                sacnTransport: value => ["multicast", "unicast"].includes(value),
                sacnMinPriority: value => integer(value, 0, 200),
                displayAutoOff: value => typeof value === "boolean",
                relayOffTime: value => integer(value, 0, 30)
            }
        },
        network: {
            path: "/api/config/network",
            validate: {
                dhcp: value => typeof value === "boolean",
                ip: value => typeof value === "string" && ipv4(value) === value,
                netmask: value => typeof value === "string" &&
                    (ipv4(value, true) === value || value === "0.0.0.0" || value === "255.255.255.255"),
                gateway: value => typeof value === "string" && ipv4(value) === value,
                dns1: value => typeof value === "string" && ipv4(value) === value,
                dns2: value => typeof value === "string" && ipv4(value) === value
            }
        }
    };

    function normalizeFrame(data, fallback)
    {
        const source = choice(data?.source, modes);
        const universe = source === "artnet" && integer(data.universe, 0, 32767) ||
            source === "sacn" && integer(data.universe, 1, 63999) ? data.universe : null;
        const state = choice(data?.state, sourceStates) ?? fallback;
        const slots = source && state === "receiving" && Array.isArray(data.slots)
            ? data.slots.slice(0, 512).map(value => integer(value, 0, 255) ? value : null) : [];
        return { source, state, universe, slots };
    }

    function readGroup(name, value)
    {
        if (!value || typeof value !== "object") return null;
        const validators = groups[name].validate;
        const entries = Object.keys(validators).map(key => [key, value[key]]);
        return entries.every(([key, val]) => validators[key](val)) ? Object.fromEntries(entries) : null;
    }

    function createAdapter(request = (...args) => fetch(...args))
    {
        const previousCounters = [null, null];
        const config = {};
        let status = normalizeStatus(null, "unavailable");
        let monitor = null;
        let monitorSource = null;
        let configGeneration = 0;
        let statusRequest = 0;
        let statusApplied = 0;

        function normalizeStatus(data, connection)
        {
            const { device, runtime, diagnostics } = data ?? {};
            const absent = connection === "offline" ? "offline" : "unknown";
            const signal = Object.fromEntries(modes.map(source => [
                source, normalizeFrame({ ...diagnostics?.sources?.[source], source }, absent)
            ]));
            const ethernet = range(2, index =>
            {
                const port = Array.isArray(runtime?.ethernet) ?
                    runtime.ethernet.find(entry => entry?.port === index + 1) : null;
                const link = nullableBoolean(port?.link);
                const previous = previousCounters[index];
                const count = link === true && uint32(port?.activityCount) ? port.activityCount : null;
                previousCounters[index] = count;
                return {
                    link,
                    activity: count === null || previous === null ? null : count !== previous,
                    speedMbps: integer(port?.speedMbps, 1, 100) && link ? port.speedMbps : null
                };
            });
            const panel = Object.fromEntries(["dmx", "net"].map(key =>
                [key, choice(runtime?.panel?.[key], ledStates) ?? absent]));
            panel.conn = typeof runtime?.relayEnableCommand === "boolean"
                ? runtime.relayEnableCommand ? "on" : "off" : absent;
            return {
                connection,
                device: device && Object.fromEntries(
                    ["brand", "model", "firmware", "modelId", "manufacturerId", "uid", "mac"].map(key =>
                        [key, typeof device[key] === "string" ? device[key] : null])),
                runtime: {
                    portMode: choice(runtime?.portMode, Object.keys(portNames)),
                    dmxAddress: integer(runtime?.dmxAddress, 1, 512) ? runtime.dmxAddress : null,
                    activeSource: choice(runtime?.activeSource, modes),
                    relayManualMode: nullableBoolean(runtime?.relayManualMode),
                    relayRevision: uint32(runtime?.relayRevision) ? runtime.relayRevision : null,
                    relayEnableCommand: nullableBoolean(runtime?.relayEnableCommand),
                    panel, ethernet,
                    relays: range(12, index => nullableBoolean(runtime?.relays?.[index])),
                    inputs: range(4, index => nullableBoolean(runtime?.inputs?.[index])),
                    network: runtime?.network && Object.fromEntries(
                        ["ip", "netmask", "gateway", "dns1", "dns2", "dhcp"].map(key =>
                            [key, groups.network.validate[key](runtime.network[key]) ? runtime.network[key] : null]))
                },
                diagnostics: {
                    sources: signal,
                    rdm: diagnostics?.rdm && {
                        enabled: nullableBoolean(diagnostics.rdm.enabled),
                        ...Object.fromEntries(["validRequests", "lateRequests", "badPackets", "busyRequests"]
                            .map(key => [key, uint32(diagnostics.rdm[key]) ? diagnostics.rdm[key] : null]))
                    }
                }
            };
        }

        async function json(path, options, readError = false)
        {
            const controller = new AbortController();
            const timer = setTimeout(() => controller.abort(), 4000);
            try
            {
                const response = await request(path, { cache: "no-store", redirect: "error", signal: controller.signal, ...options });
                if (!response.ok && !readError) return { code: response.status };
                try { return { data: await response.json(), code: response.status }; }
                catch { return { code: controller.signal.aborted ? 0 : response.status }; }
            }
            catch { return { code: 0 }; }
            finally { clearTimeout(timer); }
        }

        async function pollStatus()
        {
            const seq = ++statusRequest;
            const { data, code } = await json("/api/status.json");
            if (seq < statusApplied) return status;
            statusApplied = seq;
            const online = data && typeof data === "object" &&
                ("runtime" in data || "device" in data || "diagnostics" in data);
            status = normalizeStatus(online ? data : null, online ? "online" : code === 0 ? "offline" : "unavailable");
            return status;
        }

        async function commandRelay(index, on, revision)
        {
            const mode = index === 0;
            if ((!mode && !integer(index, 1, 12)) || typeof on !== "boolean" ||
                !uint32(revision))
                return { code: 400, verified: false };
            const body = mode ? { enabled: on, revision } : { index, on, revision };
            const { data, code } = await json(mode ? "/api/relay/manual" : "/api/relay/output", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(body)
            }, true);
            // Conferma con una nuova lettura, anche se la risposta POST è andata persa.
            const current = await pollStatus();
            const { runtime } = current;
            const matches = mode ? runtime.relayManualMode === on :
                runtime.relayManualMode === true && runtime.relays[index - 1] === on;
            return { code, error: data?.error,
                verified: code === 200 && data?.accepted === true && current.connection === "online" && matches };
        }

        return {
            readStatus: () => status,
            readConfig: group => config[group] ?? null,
            readMonitor: source => source === monitorSource && monitor ? monitor :
                normalizeFrame(null, status.connection === "offline" ? "offline" : "unknown"),
            pollStatus,
            commandRelay,
            async pollConfig()
            {
                const generation = configGeneration;
                const { data } = await json("/api/config.json");
                if (generation !== configGeneration) return;
                for (const name of Object.keys(groups)) config[name] = readGroup(name, data?.[name]);
            },
            async pollMonitor(source)
            {
                if (source !== "active" && !modes.includes(source)) return;
                const { data, code } = await json("/api/monitor.json?source=" + source);
                monitorSource = source;
                monitor = normalizeFrame(data, code === 0 ? "offline" : "unknown");
            },
            async saveConfig(name, patch)
            {
                const group = Object.hasOwn(groups, name) ? groups[name] : null;
                if (!group || !Object.entries(patch).every(([key, value]) =>
                    Object.hasOwn(group.validate, key) && group.validate[key](value)))
                    return { code: 400 };
                ++configGeneration;
                const { data, code } = await json(group.path, {
                    method: "POST", headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(patch)
                });
                ++configGeneration;
                const saved = code === 200 ? readGroup(name, data?.[name]) : null;
                if (saved) config[name] = saved;
                return { saved, code };
            }
        };
    }

    return { sources, portNames, effectiveMode, ipv4, createAdapter };
})();
