frappe.ready(() => {
    const shell = document.querySelector(".attendance-shell");
    if (!shell || !document.getElementById("attendance-message")) return;
    const site = shell.dataset.site;
    const message = document.getElementById("attendance-message");
    const button = document.getElementById("attendance-action");
    const retry = document.getElementById("attendance-retry");
    let state, action;
    const call = async (method, args = {}) => {
        const response = await frappe.call({method: "construction_core." + method, args: {site, ...args}, type: "POST"});
        return response.message;
    };
    const notice = (text, error = false) => {
        message.textContent = text;
        message.classList.toggle("is-error", error);
        message.hidden = false;
    };
    const errorText = (error) => {
        // Server messages are text, never HTML supplied by a QR or account name.
        try {
            const messages = JSON.parse(error.responseJSON?._server_messages || "[]");
            if (messages.length) return JSON.parse(messages[0]).message.replace(/<[^>]*>/g, "");
        } catch (_) { /* Fall through to the retry message. */ }
        return __("Attendance could not be saved. Check your connection and retry.");
    };
    const dateTime = (value) => value ? frappe.datetime.str_to_user(value) : "";
    const render = (data) => {
        state = data;
        const current = data.open_session;
        const sameSite = current && current.project === data.project.name;
        action = !current ? "IN" : sameSite ? "OUT" : "TRANSFER";
        document.getElementById("attendance-current").setAttribute("aria-busy", "false");
        document.getElementById("attendance-employee").textContent = data.employee.employee_name;
        document.getElementById("attendance-state").textContent = current ? __("Checked in") : __("Ready to check in");
        document.getElementById("attendance-detail").textContent = current
            ? __("{0} · since {1}", [current.project_name || current.project, dateTime(current.check_in)])
            : __("Your time will be recorded at {0}.", [data.project.project_name]);
        if (current?.planned_start) document.getElementById("attendance-detail").textContent += " · " +
            __("Planned: {0}–{1} · {2} min allowance", [dateTime(current.planned_start), dateTime(current.planned_end), current.planned_grace_minutes]);
        button.textContent = action === "IN" ? __("Check In") : action === "OUT" ? __("Check Out") : __("Transfer to this site");
        button.disabled = data.device_ready === false;
        if (data.device_message) notice(data.device_message, true);
        const visits = document.getElementById("attendance-visits");
        visits.replaceChildren();
        (data.sessions || []).forEach((row) => {
            const item = document.createElement("div"); item.className = "attendance-visit";
            const name = document.createElement("strong"); name.textContent = row.project_name || row.project;
            const times = document.createElement("div");
            times.textContent = dateTime(row.check_in) + " — " + (row.check_out ? dateTime(row.check_out) : __("Still checked in"));
            item.append(name, times); visits.append(item);
        });
        document.getElementById("attendance-history").hidden = !(data.sessions || []).length;
    };
    async function load() {
        button.disabled = true; retry.hidden = true;
        try {
            await call("registration.finish_registration");
            render(await call("attendance.get_status"));
        } catch (error) {
            notice(errorText(error), true); retry.hidden = false;
        }
    }
    function location() {
        document.getElementById("attendance-gps").textContent = __("Checking your location…");
        return new Promise((resolve, reject) => {
            if (!navigator.geolocation) return reject(new Error(__("Location is unavailable in this browser. Use HTTPS and enable location access.")));
            navigator.geolocation.getCurrentPosition(resolve, (error) => {
                const text = error.code === 1 ? __("Allow location access in your browser, then retry.")
                    : error.code === 3 ? __("Location check timed out. Move outdoors and retry.")
                        : __("Your location could not be found. Enable GPS and retry.");
                reject(new Error(text));
            }, {enableHighAccuracy: true, maximumAge: 0, timeout: 20000});
        });
    }
    if (shell.dataset.loggedIn === "0") {
        document.getElementById("show-registration").addEventListener("click", () => {
            document.getElementById("attendance-welcome").hidden = true;
            document.getElementById("attendance-registration").hidden = false;
            document.getElementById("first_name").focus();
        });
        document.getElementById("attendance-signup").addEventListener("submit", async (event) => {
            event.preventDefault();
            const submit = event.target.querySelector("[type=submit]"); submit.disabled = true;
            try {
                const args = Object.fromEntries(new FormData(event.target));
                const data = await call("registration.register_employee", args);
                notice(data?.message || __("Check your email to finish setting up your account, or sign in if already registered."));
                event.target.hidden = true;
            } catch (error) { notice(errorText(error), true); }
            finally { submit.disabled = false; }
        });
        return;
    }
    button.addEventListener("click", async () => {
        if (!state || button.disabled) return;
        const selectedAction = action;
        if (selectedAction === "TRANSFER" && !window.confirm(__("End your visit at {0} and check in at {1} now?", [state.open_session.project_name || state.open_session.project, state.project.project_name]))) return;
        button.disabled = true;
        try {
            const position = await location();
            // Retain the same ID after a network failure so a successful request cannot be duplicated.
            const key = "site-attendance:" + state.employee.name + ":" + site + ":" + selectedAction;
            let requestId = sessionStorage.getItem(key);
            if (!requestId) { requestId = crypto.randomUUID(); sessionStorage.setItem(key, requestId); }
            const result = await call("attendance.record_attendance", {
                action: selectedAction, request_id: requestId, latitude: position.coords.latitude,
                longitude: position.coords.longitude, accuracy: position.coords.accuracy, captured_at: position.timestamp,
            });
            sessionStorage.removeItem(key);
            notice(__("Saved at {0}.", [dateTime(result.saved_at)]));
            document.getElementById("attendance-gps").textContent = __("Location confirmed.");
            render(await call("attendance.get_status"));
        } catch (error) {
            notice(error instanceof Error ? error.message : errorText(error), true);
            document.getElementById("attendance-gps").textContent = __("Nothing is confirmed until a saved time appears. Retry if needed.");
        } finally { button.disabled = state?.device_ready === false; }
    });
    retry.addEventListener("click", load);
    load();
});
