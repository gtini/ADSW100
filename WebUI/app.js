"use strict";

(() =>
{
    const { sources, portNames, effectiveMode, ipv4, createAdapter } = window.ADSWData;
    const adapter = createAdapter();
    const byId = id => document.getElementById(id);
    const all = (selector, root = document) => [...root.querySelectorAll(selector)];
    const unavailable = "Not available";
    const signalLabels = {
        receiving: "Receiving", inactive: "No signal", timeout: "Timeout",
        offline: "Offline", unknown: unavailable
    };
    const ledLabels = { on: "On", off: "Off", blink: "Blinking", unknown: unavailable, offline: "Offline" };
    const pages = all("[data-page]");
    const nav = all(".header-nav .nav-link");
    const bindings = all("[data-bind]");
    let activePage;
    let monitorSnapshot = null;
    let channelCells = [];
    let channelKey = "";
    let needsConfig = false;
    let needsMonitor = false;
    let polling = false;
    let saving = false;
    let relayPending = null;
    let relayMessageRevision = null;

    function element(tag, className, content)
    {
        const node = document.createElement(tag);
        node.className = className;
        if (content !== undefined) node.textContent = content;
        return node;
    }

    function write(node, value)
    {
        if (node.textContent !== value) node.textContent = value;
    }

    function stateText(node, state, label)
    {
        node.dataset.state = state;
        write(node, label);
    }

    function bitState(value, offline)
    {
        if (value === true) return "on";
        if (value === false) return "off";
        return offline ? "offline" : "unknown";
    }

    function led(color = "green")
    {
        const node = element("i", "status-led");
        node.dataset.color = color;
        node.setAttribute("aria-hidden", "true");
        return node;
    }

    function ledTile(label, color)
    {
        const tile = element("div", "status-tile");
        const light = led(color);
        const state = element("span", "state-text");
        tile.append(element("span", "tile-label", label), light, state);
        return {
            tile,
            render(value)
            {
                light.dataset.state = value;
                stateText(state, value, ledLabels[value]);
            }
        };
    }

    function relayCanCommand(status, index)
    {
        const { runtime, connection } = status;
        if (connection !== "online" || runtime.relayManualMode === null ||
            runtime.relayRevision === null || relayPending !== null)
            return false;
        if (index === 0 && runtime.relayManualMode) return true;
        return runtime.relayEnableCommand === true &&
            (index === 0 || (runtime.relayManualMode && runtime.relays[index - 1] !== null));
    }

    function relayTile(index)
    {
        const item = ledTile(`Relay ${index}`);
        const button = element("button", "btn btn-sm theme-button relay-command");
        button.type = "button";
        button.disabled = true;
        button.addEventListener("click", () => void commandRelay(index));
        item.tile.append(button);
        return {
            tile: item.tile,
            render(status)
            {
                const on = status.runtime.relays[index - 1];
                item.render(bitState(on, status.connection === "offline"));
                const action = on === null ? "ON / OFF" : on ? "Set OFF" : "Set ON";
                write(button, relayPending === index ? "Working…" : action);
                button.setAttribute("aria-label", `Relay ${index}: ${relayPending === index ? "Working" : action}`);
                button.disabled = !relayCanCommand(status, index);
            }
        };
    }

    function renderRelayControls(status)
    {
        const { runtime, connection } = status;
        const mode = byId("relay-mode");
        const active = runtime.relayManualMode === true;
        byId("relay-controls").dataset.manual = String(active);
        byId("relay-warning").hidden = !active;
        if (relayMessageRevision !== null && relayMessageRevision !== runtime.relayRevision)
        {
            write(byId("relay-message"), "");
            relayMessageRevision = null;
        }
        write(mode, relayPending === 0 ? "Working…" : active ? "Exit manual mode" : "Enable manual");
        mode.disabled = !relayCanCommand(status, 0);
        let help = "";
        if (connection !== "online" || runtime.relayManualMode === null) help = "Relay control status unavailable.";
        else if (!runtime.relayEnableCommand && !active) help = "Relay enable command unavailable.";
        if (active) help = [help, "Returning to automatic control can change outputs immediately."].filter(Boolean).join(" ");
        const note = byId("relay-help");
        write(note, help);
        note.hidden = help === "";
    }

    async function commandRelay(index)
    {
        const status = adapter.readStatus();
        if (!relayCanCommand(status, index)) return;
        const { runtime } = status;
        const on = index === 0 ? !runtime.relayManualMode : !runtime.relays[index - 1];
        relayPending = index;
        relayMessageRevision = null;
        const message = byId("relay-message");
        write(message, "");
        render();
        const { code, error, verified } = await adapter.commandRelay(index, on, runtime.relayRevision);
        relayPending = null;
        if (verified) relayMessageRevision = adapter.readStatus().runtime.relayRevision;
        const errors = {
            relay_not_manual: "Manual mode has ended. Check the current state.",
            relay_state_changed: "The controls changed on the device. Review the current state.",
            relay_in_progress: "The relay is completing a pulse or guard interval. Try again.",
            relay_unavailable: "Relay command unavailable on the device."
        };
        const failures = {
            0: "Connection lost during the command. Check the current state.",
            200: "The command could not be confirmed. Check the current state.",
            403: "Access to relay controls denied.",
            503: "Device busy. Check the current state before retrying."
        };
        write(message, verified ? (index ? `Relay ${index} set to ${on ? "ON" : "OFF"}.` :
            on ? "Manual mode enabled." : "Automatic control restored.") :
            errors[error] ?? failures[code] ?? "The device rejected the relay command.");
        render();
    }

    function ethernetTile(number)
    {
        const tile = element("div", "ethernet-tile");
        const title = element("div", "ethernet-title");
        const speed = element("span", "metric-label");
        title.append(element("strong", "tile-label", `ETH ${number}`), speed);
        tile.append(title);

        function indicator(name, color)
        {
            const row = element("div", "ethernet-led");
            const label = element("span", "ethernet-led-name");
            const light = led(color);
            const state = element("span", "state-text");
            label.append(light, document.createTextNode(name));
            row.append(label, state);
            tile.append(row);
            return (value, text) =>
            {
                light.dataset.state = value;
                stateText(state, value, text);
            };
        }

        const showLink = indicator("Link", "orange");
        const showActivity = indicator("Activity", "green");
        return {
            tile,
            render(port, offline)
            {
                const link = bitState(port?.link, offline);
                const activity = port?.activity === true ? "blink" : bitState(port?.activity, offline);
                write(speed, port?.speedMbps ? `${port.speedMbps} Mb/s` : "");
                showLink(link, { on: "Up", off: "Down" }[link] ?? ledLabels[link]);
                showActivity(activity, { blink: "Traffic", off: "Idle" }[activity] ?? ledLabels[activity]);
            }
        };
    }

    function sourceRow(key)
    {
        const tile = element("div", "signal-row");
        const description = element("div", "");
        const detail = element("small", "");
        const state = element("span", "state-label");
        description.append(element("strong", "", sources[key]), detail);
        tile.append(description, state);
        return {
            tile,
            render(source, active)
            {
                const parts = [];
                if (source.universe !== null) parts.push(`Universe ${source.universe}`);
                if (active) parts.push("Selected source");
                write(detail, parts.join(" · "));
                stateText(state, source.state === "receiving" ? "on" : source.state, signalLabels[source.state]);
            }
        };
    }

    function mountWidgets()
    {
        return all("[data-widget]").map(container =>
        {
            const kind = container.dataset.widget;
            const page = container.closest("[data-page]").dataset.page;
            let tiles;
            let render;

            if (kind === "ethernet")
            {
                tiles = [ethernetTile(1), ethernetTile(2)];
                render = ({ runtime, connection }) =>
                    tiles.forEach((item, index) => item.render(runtime.ethernet[index], connection === "offline"));
            }
            else if (kind === "sources")
            {
                const keys = Object.keys(sources);
                tiles = keys.map(sourceRow);
                render = ({ runtime, diagnostics }) => tiles.forEach((item, index) =>
                {
                    const key = keys[index];
                    item.render(diagnostics.sources[key], key === runtime.activeSource);
                });
            }
            else if (kind === "panel")
            {
                const indicators = [["conn", "SYS"], ["dmx", "DMX"], ["net", "NET"]];
                tiles = indicators.map(([, label]) => ledTile(label));
                tiles[0].tile.title = "SYS: relay enable command (watchdog retrigger). No hardware feedback.";
                render = ({ runtime }) =>
                    tiles.forEach((item, index) => item.render(runtime.panel[indicators[index][0]]));
            }
            else if (kind === "relays" && page === "home")
            {
                tiles = Array.from({ length: 12 }, (_, index) => relayTile(index + 1));
                render = status =>
                {
                    renderRelayControls(status);
                    tiles.forEach(item => item.render(status));
                };
            }
            else
            {
                const [label, count] = kind === "relays" ? ["Relay", 12] : ["IN", 4];
                tiles = Array.from({ length: count }, (_, index) => ledTile(`${label} ${index + 1}`));
                render = ({ runtime, connection }) => tiles.forEach((item, index) =>
                    item.render(bitState(runtime[kind][index], connection === "offline")));
            }

            container.append(...tiles.map(item => item.tile));
            return { page, render };
        });
    }

    const widgets = mountWidgets();

    function refreshStatus()
    {
        const status = adapter.readStatus();
        const { device, runtime, diagnostics, connection } = status;
        const { activeSource, network, relays } = runtime;
        const config = adapter.readConfig("configuration");
        const universe = activeSource ? diagnostics.sources[activeSource].universe : null;
        const activeLabel = activeSource
            ? sources[activeSource] + (universe === null ? "" : ` · U ${universe}`)
            : connection === "offline" ? "Offline"
                : diagnostics.sources.dmx.state === "unknown" ? unavailable : "No signal";
        const values = {
            identity: device && `${device.brand} / ${device.model}`,
            brand: device?.brand, model: device?.model, firmware: device?.firmware,
            manufacturer: device?.manufacturerId, "model-id": device?.modelId,
            uid: device?.uid, mac: device?.mac, ip: network?.ip, netmask: network?.netmask,
            gateway: network?.gateway, dns1: network?.dns1, dns2: network?.dns2,
            "net-mode": network?.dhcp === true ? "DHCP lease" : network?.dhcp === false ? "Static" : unavailable,
            port: portNames[runtime.portMode], active: activeLabel, address: runtime.dmxAddress,
            connection: { online: "Online", offline: "Offline" }[connection] ?? unavailable,
            rdm: typeof diagnostics.rdm?.enabled === "boolean"
                ? diagnostics.rdm.enabled ? "Responder enabled" : "Responder disabled" : null,
            "rdm-requests": diagnostics.rdm?.validRequests,
            "rdm-errors": diagnostics.rdm ? ["lateRequests", "badPackets", "busyRequests"]
                .map(key => diagnostics.rdm[key] ?? "—").join(" / ") : null,
            "relay-count": relays.every(value => value !== null)
                ? `${relays.filter(Boolean).length} / ${relays.length} on` : unavailable,
            "artnet-universe": config?.artnetUniverse, "sacn-universe": config?.sacnUniverse,
            "sacn-transport": config ? config.sacnTransport === "multicast" ? "Multicast" : "Unicast" : null,
            "sacn-min-priority": config?.sacnMinPriority
        };

        write(byId("header-model"), device?.model ?? "ADSW100 Web UI");
        write(byId("header-brand"), device?.brand ?? "");
        document.title = `${device?.model ?? "ADSW100"} · ${activePage}`;
        for (const node of bindings)
        {
            const key = node.dataset.bind;
            if (key === "connection") node.dataset.state = connection === "online" ? "on" : connection;
            write(node, String(values[key] ?? unavailable));
        }
        for (const widget of widgets)
        {
            if (widget.page === activePage) widget.render(status);
        }
        return status;
    }

    function makeChannel(slot, relayIndex)
    {
        const tile = element("div", "monitor-channel");
        const unavailableSlot = slot === null || slot > 512;
        const kind = unavailableSlot ? "Relay" : "Slot";
        const number = unavailableSlot ? relayIndex + 1 : slot;
        const value = element("span", "monitor-channel-value");
        const bar = element("progress", "monitor-bar");
        bar.max = 255;
        bar.setAttribute("aria-label", `${kind} ${number} level`);
        tile.append(element("span", "monitor-channel-kind", kind),
            element("span", "monitor-channel-number", String(number)), value, bar);
        return { tile, slot, value, bar, unavailableSlot };
    }

    function refreshMonitor(status, force = false)
    {
        const live = byId("monitor-live").checked;
        if (force || live || monitorSnapshot === null)
        {
            monitorSnapshot = {
                frame: adapter.readMonitor(byId("monitor-source").value),
                address: status.runtime.dmxAddress
            };
        }
        const { frame, address } = monitorSnapshot;
        const scope = byId("monitor-scope").value;
        const graphics = byId("monitor-display").value === "graphic";
        const key = scope === "all" ? scope : `${scope}:${address}`;
        const grid = byId("channels");
        if (channelKey !== key)
        {
            channelKey = key;
            grid.dataset.scope = scope;
            const count = scope === "all" ? 512 : 12;
            channelCells = Array.from({ length: count }, (_, index) => scope === "all"
                ? makeChannel(index + 1, null) : makeChannel(address === null ? null : address + index, index));
            grid.replaceChildren(...channelCells.map(cell => cell.tile));
            grid.scrollTop = 0;
        }
        for (const cell of channelCells)
        {
            const level = frame.slots[cell.slot - 1];
            write(cell.value, level == null ? "—" : String(level));
            cell.value.setAttribute("aria-label", cell.unavailableSlot ? cell.slot === null ? "DMX address unavailable" : "No assigned slot"
                : level == null ? "Level unavailable" : `Level ${level}`);
            cell.bar.hidden = !graphics || level == null;
            cell.bar.value = level ?? 0;
        }
        const sourceLabel = frame.source ? `${sources[frame.source]}${frame.universe === null ? "" : ` U ${frame.universe}`} · ` : "";
        stateText(byId("frame-state"), frame.state === "receiving" ? "on" : frame.state,
            live ? sourceLabel + signalLabels[frame.state] : "Paused · " + sourceLabel + signalLabels[frame.state]);
    }

    function render(forceMonitor = false)
    {
        const status = refreshStatus();
        if (activePage === "monitor") refreshMonitor(status, forceMonitor);
    }

    function route(focus)
    {
        const requested = location.hash.slice(1);
        activePage = pages.some(page => page.dataset.page === requested) ? requested : "home";
        for (const page of pages) page.hidden = page.dataset.page !== activePage;
        for (const link of nav)
        {
            const selected = link.hash === "#" + activePage;
            link.classList.toggle("active", selected);
            if (selected) link.setAttribute("aria-current", "page");
            else link.removeAttribute("aria-current");
        }
        needsConfig = !adapter.readConfig("configuration") || ["configuration", "network"].includes(activePage);
        needsMonitor = activePage === "monitor";
        render();
        void poll();
        if (focus)
        {
            window.scrollTo(0, 0);
            byId(activePage + "-title").focus({ preventScroll: true });
        }
    }

    function applyTheme(theme)
    {
        const light = theme === "light";
        document.documentElement.dataset.bsTheme = light ? "light" : "dark";
        byId("theme").setAttribute("aria-label", light ? "Light theme. Switch to dark" : "Dark theme. Switch to light");
        byId("theme").setAttribute("aria-pressed", String(light));
        write(byId("theme-label"), light ? "Light" : "Dark");
    }

    try { applyTheme(localStorage.getItem("adsw100-theme")); }
    catch { applyTheme("dark"); }
    byId("theme").addEventListener("click", () =>
    {
        const theme = document.documentElement.dataset.bsTheme === "dark" ? "light" : "dark";
        applyTheme(theme);
        try { localStorage.setItem("adsw100-theme", theme); }
        catch { /* Il tema resta attivo per la pagina corrente. */ }
    });

    function readField(field)
    {
        if (field.type === "checkbox") return field.checked;
        if (field.type === "number") return field.valueAsNumber;
        if (field.name === "displayAutoOff") return field.value === "true";
        if (field.name === "autoPriority") return Number(field.value);
        return field.value;
    }

    function changeControls(group, controls, available)
    {
        for (const field of controls) field.disabled = !available;
        if (group === "network")
        {
            for (const field of controls)
            {
                if (field.name !== "dhcp") field.disabled = !available || byId("dhcp").checked;
            }
            return;
        }

        const portMode = byId("port-mode").value;
        const sourceMode = byId("source-mode").value;
        const mode = effectiveMode({ portMode, sourceMode });
        byId("source-mode").disabled = !available || portMode !== "in";
        byId("source-note").hidden = !portMode;
        write(byId("source-note"), portMode === "in" ? "Used when the DMX port is in IN mode."
            : "The Node role selects the source. This setting is retained for IN.");

        function toggle(id, visible)
        {
            const field = byId(id);
            field.hidden = !visible;
            field.querySelector("input, select").disabled = !available || !visible;
        }

        toggle("priority-field", mode === "auto");
        toggle("artnet-field", mode === "auto" || mode === "artnet");
        for (const id of ["sacn-universe-field", "sacn-transport-field", "sacn-priority-field"])
            toggle(id, mode === "auto" || mode === "sacn");
        byId("protocol-note").hidden = mode !== "dmx";
    }

    function wireForm(group)
    {
        const form = byId(group + "-form");
        const controls = all("[name]", form);
        const notice = form.querySelector(".form-status");
        const save = form.querySelector('[type="submit"]');
        const discard = form.querySelector('[type="reset"]');
        let baseline;
        let message = "";
        let error = false;

        const hasDraft = () => baseline !== null && controls.some(field =>
            !field.disabled && !Object.is(readField(field), baseline[field.name]));

        function validate(field)
        {
            field.setCustomValidity("");
            if (group === "network" && field.name !== "dhcp" && !field.disabled
                && ipv4(field.value, field.name === "netmask") === null)
            {
                field.setCustomValidity(field.name === "netmask"
                    ? "Enter a contiguous subnet mask or a prefix from 1 to 31."
                    : "Enter a valid IPv4 address.");
            }
            if (field.validity.valid) field.removeAttribute("aria-invalid");
        }

        function update()
        {
            const available = baseline !== null && adapter.readConfig(group) !== null && adapter.readStatus().connection !== "offline";
            changeControls(group, controls, available);
            const dirty = available && hasDraft();
            save.disabled = !dirty || saving;
            discard.disabled = !dirty || saving;
            for (const field of controls) field.disabled ||= saving;
            notice.dataset.error = String(error);
            write(notice, message || (!available ? "Settings not available." : dirty ? "Unsaved changes" : ""));
        }

        function reset()
        {
            baseline = adapter.readConfig(group);
            for (const field of controls)
            {
                field.setCustomValidity("");
                field.removeAttribute("aria-invalid");
                if (baseline === null)
                {
                    if (field.type === "checkbox") field.checked = false;
                    else if (field.tagName === "SELECT") field.selectedIndex = -1;
                    else field.value = "";
                    continue;
                }
                if (field.type === "checkbox") field.checked = baseline[field.name];
                else field.value = baseline[field.name];
            }
            update();
        }

        form.addEventListener("input", event =>
        {
            message = "";
            error = false;
            validate(event.target);
            update();
        });
        form.addEventListener("reset", event =>
        {
            event.preventDefault();
            message = "";
            error = false;
            reset();
        });
        form.addEventListener("submit", async event =>
        {
            event.preventDefault();
            if (save.disabled) return;
            const patch = {};
            for (const field of controls.filter(field => !field.disabled))
            {
                validate(field);
                if (!field.validity.valid)
                {
                    field.setAttribute("aria-invalid", "true");
                    message = "Check the highlighted field.";
                    error = true;
                    update();
                    field.reportValidity();
                    return;
                }
                const value = readField(field);
                if (value !== baseline[field.name])
                    patch[field.name] = group === "network" && field.name !== "dhcp"
                        ? ipv4(value, field.name === "netmask") : value;
            }
            saving = true;
            message = "Saving…";
            error = false;
            forms.forEach(item => item.update());
            const { saved, code } = await adapter.saveConfig(group, patch);
            saving = false;
            if (saved)
            {
                message = "Settings saved.";
                reset();
                monitorSnapshot = null;
                needsMonitor = activePage === "monitor";
            }
            else
            {
                error = true;
                message = {
                    0: "Connection lost. Reload the settings to confirm the outcome.",
                    200: "Save could not be verified. Reload the settings before retrying.",
                    404: "Saving is not available on this device.",
                    405: "Saving is not available on this device.",
                    501: "Saving is not available on this device.",
                    409: "Settings changed on the device. Check the current configuration before retrying.",
                    413: "The configuration request is too large.",
                    500: "EEPROM save failed. The device kept the previous active settings.",
                    503: "Device busy. Retry when the panel and serial bus are idle."
                }[code] ?? "The device rejected the settings.";
            }
            forms.forEach(item => item.update());
            render();
            void poll();
        });
        reset();
        return {
            update,
            sync()
            {
                if (!hasDraft()) reset();
                else update();
            }
        };
    }

    const forms = ["configuration", "network"].map(wireForm);

    async function poll()
    {
        if (polling || saving || relayPending !== null || document.hidden) return;
        polling = true;
        try
        {
            await adapter.pollStatus();
            if (needsConfig && !saving)
            {
                needsConfig = false;
                await adapter.pollConfig();
                forms.forEach(form => form.sync());
            }
            forms.forEach(form => form.update());
            if (activePage === "monitor" && !saving && !document.hidden &&
                (needsMonitor || byId("monitor-live").checked))
            {
                const source = byId("monitor-source").value;
                const refresh = needsMonitor;
                needsMonitor = false;
                await adapter.pollMonitor(source);
                render(refresh && byId("monitor-source").value === source);
            }
            else render();
        }
        finally
        {
            polling = false;
        }
    }

    byId("relay-mode").addEventListener("click", () => void commandRelay(0));
    byId("monitor-source").addEventListener("change", () =>
    {
        needsMonitor = true;
        monitorSnapshot = null;
        render();
        void poll();
    });
    for (const id of ["monitor-scope", "monitor-display", "monitor-live"])
        byId(id).addEventListener("change", () => render());

    setInterval(poll, 1500);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) void poll(); });
    window.addEventListener("hashchange", () => route(true));
    document.querySelector(".skip-link").addEventListener("click", event =>
    {
        event.preventDefault();
        byId("main").focus();
    });
    route(false);
})();
