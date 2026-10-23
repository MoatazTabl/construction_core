frappe.ready(() => {
    const shell = document.querySelector(".attendance-shell");
    if (!shell || !document.getElementById("attendance-message")) return;

    const site = shell.dataset.site;
    const message = document.getElementById("attendance-message");
    const button = document.getElementById("attendance-action");
    const buttonText = document.getElementById("attendance-action-text") || button;
    const buttonSpinner = document.getElementById("attendance-spinner");
    const retry = document.getElementById("attendance-retry");

    // Live GPS elements
    const gpsBeacon = document.getElementById("gps-pulse-beacon");
    const gpsBadge = document.getElementById("gps-accuracy-badge");
    const gpsBadgeText = document.getElementById("gps-badge-text") || gpsBadge;
    const gpsDistanceVal = document.getElementById("gps-distance-val");
    const gpsRadiusVal = document.getElementById("gps-radius-val");
    const gpsAccuracyVal = document.getElementById("gps-accuracy-val");
    const gpsZoneBanner = document.getElementById("gps-zone-banner");
    const gpsZoneStatus = document.getElementById("gps-zone-status");
    const gpsRefreshBtn = document.getElementById("gps-refresh-btn");
    const gpsHelpText = document.getElementById("attendance-gps");
    const statusDot = document.getElementById("attendance-status-dot");
    const detailBox = document.getElementById("attendance-detail-box");

    let state = null;
    let action = "IN";
    let serverTimeOffset = 0; // ms difference: (server_time * 1000) - Date.now()

    // GPS tracking variables
    let watchId = null;
    let bestFix = null;
    let lastFix = null;

    const call = async (method, args = {}) => {
        const response = await frappe.call({
            method: "construction_core." + method,
            args: { site, ...args },
            type: "POST"
        });
        return response.message;
    };

    const notice = (text, error = false) => {
        message.textContent = text;
        message.classList.toggle("is-error", error);
        message.hidden = false;
    };

    const errorText = (error) => {
        try {
            const messages = JSON.parse(error.responseJSON?._server_messages || "[]");
            if (messages.length) return JSON.parse(messages[0]).message.replace(/<[^>]*>/g, "");
        } catch (_) { /* Fall through to the retry message. */ }
        return __("Attendance could not be saved. Check your connection and retry.");
    };

    const dateTime = (value) => (value ? frappe.datetime.str_to_user(value) : "");

    function calculateDistance(lat1, lon1, lat2, lon2) {
        const R = 6371008.8; // Mean Earth radius in meters
        const dLat = ((lat2 - lat1) * Math.PI) / 180;
        const dLon = ((lon2 - lon1) * Math.PI) / 180;
        const a =
            Math.sin(dLat / 2) ** 2 +
            Math.cos((lat1 * Math.PI) / 180) *
            Math.cos((lat2 * Math.PI) / 180) *
            Math.sin(dLon / 2) ** 2;
        return R * 2 * Math.asin(Math.sqrt(Math.min(1, a)));
    }

    function formatDistance(m) {
        if (m === null || m === undefined || isNaN(m)) return "--";
        if (m < 1000) return Math.round(m) + " m";
        return (m / 1000).toFixed(1) + " km";
    }

    function updateGpsUI(info) {
        if (!gpsBadge) return;

        const radius = (state?.project?.radius) || 100;
        if (gpsRadiusVal) gpsRadiusVal.textContent = radius + " m";

        if (info.status === "searching") {
            if (gpsBeacon) {
                gpsBeacon.className = "gps-pulse-beacon";
            }
            gpsBadge.className = "gps-badge gps-badge-searching";
            gpsBadgeText.textContent = __("Acquiring GPS…");
            if (gpsDistanceVal) gpsDistanceVal.textContent = "--";
            if (gpsAccuracyVal) gpsAccuracyVal.textContent = "--";
            if (gpsZoneBanner) {
                gpsZoneBanner.className = "gps-zone-bar";
                if (gpsZoneStatus) gpsZoneStatus.textContent = __("Waiting for location…");
            }
            return;
        }

        if (info.status === "error") {
            if (gpsBeacon) {
                gpsBeacon.className = "gps-pulse-beacon is-error";
            }
            gpsBadge.className = "gps-badge gps-badge-error";
            gpsBadgeText.textContent = info.errorText || __("Your location could not be found. Enable GPS and retry.");
            if (gpsZoneBanner) {
                gpsZoneBanner.className = "gps-zone-bar is-outside";
                if (gpsZoneStatus) gpsZoneStatus.textContent = info.errorText || __("Allow location access in your browser, then retry.");
            }
            return;
        }

        const accuracy = Math.round(info.accuracy || 0);
        if (gpsAccuracyVal) gpsAccuracyVal.textContent = "±" + accuracy + " m";

        // Accuracy badge styling
        if (accuracy <= 15) {
            gpsBadge.className = "gps-badge gps-badge-high";
            gpsBadgeText.textContent = __("High Precision (±{0}m)", [accuracy]);
            if (gpsBeacon) gpsBeacon.className = "gps-pulse-beacon is-locked";
        } else if (accuracy <= 35) {
            gpsBadge.className = "gps-badge gps-badge-good";
            gpsBadgeText.textContent = __("Good Accuracy (±{0}m)", [accuracy]);
            if (gpsBeacon) gpsBeacon.className = "gps-pulse-beacon is-locked";
        } else if (accuracy <= 50) {
            gpsBadge.className = "gps-badge gps-badge-searching";
            gpsBadgeText.textContent = __("Refining GPS (±{0}m)…", [accuracy]);
            if (gpsBeacon) gpsBeacon.className = "gps-pulse-beacon";
        } else {
            gpsBadge.className = "gps-badge gps-badge-error";
            gpsBadgeText.textContent = __("Low Accuracy (±{0}m) · Step Outside", [accuracy]);
            if (gpsBeacon) gpsBeacon.className = "gps-pulse-beacon is-error";
        }

        // Distance & Zone Banner
        if (info.distance !== null && info.distance !== undefined) {
            const dist = Math.round(info.distance);
            if (gpsDistanceVal) gpsDistanceVal.textContent = formatDistance(dist);

            if (dist <= radius) {
                if (gpsZoneBanner) {
                    gpsZoneBanner.className = "gps-zone-bar is-inside";
                    if (gpsZoneStatus) gpsZoneStatus.textContent = __("Inside attendance area");
                }
                if (gpsHelpText) {
                    gpsHelpText.textContent = __("GPS signal ready (±{0}m).", [accuracy]);
                }
            } else {
                const diff = dist - radius;
                if (gpsZoneBanner) {
                    gpsZoneBanner.className = "gps-zone-bar is-outside";
                    if (gpsZoneStatus) {
                        gpsZoneStatus.textContent = __("Outside area · Move {0}m closer", [diff]);
                    }
                }
                if (gpsHelpText) {
                    gpsHelpText.textContent = __("You are outside this site's attendance area. Move closer and retry.");
                }
            }
        } else {
            if (gpsDistanceVal) gpsDistanceVal.textContent = "--";
            if (gpsZoneBanner) {
                gpsZoneBanner.className = "gps-zone-bar";
                if (gpsZoneStatus) gpsZoneStatus.textContent = __("Waiting for location…");
            }
        }
    }

    function onPositionSuccess(position) {
        const coords = position.coords;
        const now = Date.now();

        // Discard stale cached fix from mobile OS if older than 15s
        const readingAgeMs = Math.abs(now - position.timestamp);
        if (readingAgeMs > 15000) {
            return;
        }

        let distance = null;
        let inside = null;
        const radius = (state?.project?.radius) || 100;
        if (state?.project?.latitude != null && state?.project?.longitude != null) {
            distance = calculateDistance(
                coords.latitude,
                coords.longitude,
                state.project.latitude,
                state.project.longitude
            );
            inside = distance <= radius;
        }

        const fix = {
            latitude: coords.latitude,
            longitude: coords.longitude,
            accuracy: Math.round(coords.accuracy),
            timestamp: position.timestamp,
            acquiredAt: now,
            distance: distance,
            inside: inside
        };

        lastFix = fix;
        // Keep best fix (lowest accuracy within 12s)
        if (!bestFix || fix.accuracy < bestFix.accuracy || (now - bestFix.acquiredAt > 12000)) {
            bestFix = fix;
        }

        updateGpsUI({
            status: "locked",
            accuracy: fix.accuracy,
            distance: fix.distance,
            inside: fix.inside
        });
    }

    function onPositionError(error) {
        const text =
            error.code === 1
                ? __("Allow location access in your browser, then retry.")
                : error.code === 3
                ? __("Location check timed out. Move outdoors and retry.")
                : __("Your location could not be found. Enable GPS and retry.");
        updateGpsUI({ status: "error", errorText: text });
        if (gpsHelpText) gpsHelpText.textContent = text;
    }

    function startWatchingLocation() {
        if (!navigator.geolocation) {
            updateGpsUI({
                status: "error",
                errorText: __("Location is unavailable in this browser. Use HTTPS and enable location access.")
            });
            return;
        }
        if (watchId !== null) return;

        updateGpsUI({ status: "searching" });
        watchId = navigator.geolocation.watchPosition(
            onPositionSuccess,
            onPositionError,
            {
                enableHighAccuracy: true,
                maximumAge: 0,
                timeout: 25000
            }
        );
    }

    function refreshGps() {
        if (watchId !== null) {
            navigator.geolocation.clearWatch(watchId);
            watchId = null;
        }
        bestFix = null;
        lastFix = null;
        updateGpsUI({ status: "searching" });
        startWatchingLocation();
    }

    if (gpsRefreshBtn) {
        gpsRefreshBtn.addEventListener("click", refreshGps);
    }

    async function getPreciseLocation(targetAccuracy = 20, maxWaitMs = 8000) {
        const now = Date.now();
        // If we already have a recent high-precision fix (< 8s old)
        if (bestFix && (now - bestFix.acquiredAt < 8000) && bestFix.accuracy <= targetAccuracy) {
            return bestFix;
        }

        if (watchId === null) {
            startWatchingLocation();
        }

        return new Promise((resolve, reject) => {
            const startTime = Date.now();
            let timeoutHandle = null;

            const checkInterval = setInterval(() => {
                const elapsed = Date.now() - startTime;
                const current = bestFix;
                const isFresh = current && (Date.now() - current.acquiredAt < 10000);

                if (isFresh && current.accuracy <= targetAccuracy) {
                    clearInterval(checkInterval);
                    clearTimeout(timeoutHandle);
                    return resolve(current);
                }

                if (current && isFresh) {
                    setButtonLoading(true, __("Refining GPS (±{0}m)…", [current.accuracy]));
                } else {
                    setButtonLoading(true, __("Checking your location…"));
                }

                if (elapsed >= maxWaitMs) {
                    clearInterval(checkInterval);
                    clearTimeout(timeoutHandle);

                    if (isFresh && current.accuracy <= 50) {
                        return resolve(current);
                    } else if (current) {
                        return reject(
                            new Error(
                                __("GPS accuracy is {0}m (must be 50m or better). Please step outside under open sky and retry.", [current.accuracy])
                            )
                        );
                    } else {
                        return reject(new Error(__("Location check timed out. Move outdoors and retry.")));
                    }
                }
            }, 350);

            timeoutHandle = setTimeout(() => {
                clearInterval(checkInterval);
                if (bestFix && (Date.now() - bestFix.acquiredAt < 12000) && bestFix.accuracy <= 50) {
                    resolve(bestFix);
                } else {
                    reject(new Error(__("Location check timed out. Move outdoors and retry.")));
                }
            }, maxWaitMs + 1000);
        });
    }

    function setButtonLoading(loading, customText = null) {
        if (!button) return;
        button.disabled = loading || state?.device_ready === false;
        if (buttonSpinner) buttonSpinner.hidden = !loading;

        if (loading) {
            if (customText) {
                if (buttonText) buttonText.textContent = customText;
            }
        } else {
            const label =
                action === "IN"
                    ? __("Check In")
                    : action === "OUT"
                    ? __("Check Out")
                    : __("Transfer to this site");
            if (buttonText) buttonText.textContent = label;
        }
    }

    const render = (data) => {
        state = data;
        if (data.server_time) {
            serverTimeOffset = Math.round(data.server_time * 1000) - Date.now();
        }

        const current = data.open_session;
        const sameSite = current && current.project === data.project.name;
        action = !current ? "IN" : sameSite ? "OUT" : "TRANSFER";

        document.getElementById("attendance-current").setAttribute("aria-busy", "false");
        document.getElementById("attendance-employee").textContent = data.employee.employee_name;
        document.getElementById("attendance-state").textContent = current
            ? __("Checked in")
            : __("Ready to check in");

        if (statusDot) {
            statusDot.classList.toggle("is-checked-in", !!current);
        }

        // Action button styling
        button.classList.toggle("action-checkout", action === "OUT");

        const detail = document.getElementById("attendance-detail");
        if (current) {
            detail.textContent = __("{0} · since {1}", [
                current.project_name || current.project,
                dateTime(current.check_in)
            ]);
            if (current.planned_start) {
                detail.textContent +=
                    " · " +
                    __("Planned: {0}–{1} · {2} min allowance", [
                        dateTime(current.planned_start),
                        dateTime(current.planned_end),
                        current.planned_grace_minutes
                    ]);
            }
            if (detailBox) detailBox.hidden = false;
        } else {
            detail.textContent = __("Your time will be recorded at {0}.", [data.project.project_name]);
            if (detailBox) detailBox.hidden = false;
        }

        const label =
            action === "IN"
                ? __("Check In")
                : action === "OUT"
                ? __("Check Out")
                : __("Transfer to this site");
        if (buttonText) buttonText.textContent = label;
        button.disabled = data.device_ready === false;

        if (data.device_message) notice(data.device_message, true);

        // Visits history
        const visits = document.getElementById("attendance-visits");
        visits.replaceChildren();
        (data.sessions || []).forEach((row) => {
            const item = document.createElement("div");
            item.className = "attendance-visit";
            const name = document.createElement("strong");
            name.className = "attendance-visit-site";
            name.textContent = row.project_name || row.project;
            const times = document.createElement("div");
            times.className = "attendance-visit-time";
            times.textContent =
                dateTime(row.check_in) +
                " — " +
                (row.check_out ? dateTime(row.check_out) : __("Still checked in"));
            item.append(name, times);
            visits.append(item);
        });
        document.getElementById("attendance-history").hidden = !(data.sessions || []).length;

        // If GPS was already receiving fixes, update UI with new site info
        if (lastFix) {
            onPositionSuccess({ coords: lastFix, timestamp: lastFix.timestamp });
        } else {
            startWatchingLocation();
        }
    };

    async function load() {
        setButtonLoading(true, __("Please wait…"));
        retry.hidden = true;
        try {
            await call("registration.finish_registration");
            const data = await call("attendance.get_status");
            render(data);
        } catch (error) {
            notice(errorText(error), true);
            retry.hidden = false;
        } finally {
            setButtonLoading(false);
        }
    }

    if (shell.dataset.loggedIn === "0") {
        document.getElementById("show-registration").addEventListener("click", () => {
            document.getElementById("attendance-welcome").hidden = true;
            document.getElementById("attendance-registration").hidden = false;
            document.getElementById("first_name").focus();
        });
        document.getElementById("attendance-signup").addEventListener("submit", async (event) => {
            event.preventDefault();
            const submit = event.target.querySelector("[type=submit]");
            submit.disabled = true;
            try {
                const args = Object.fromEntries(new FormData(event.target));
                if (args.password && args.confirm_password && args.password !== args.confirm_password) {
                    notice(__("Passwords do not match."), true);
                    submit.disabled = false;
                    return;
                }
                const data = await call("registration.register_employee", args);
                if (data && data.logged_in) {
                    window.location.reload();
                    return;
                }
                notice(
                    data?.message ||
                        __("Account created successfully. Sign in with your email and password.")
                );
                event.target.hidden = true;
            } catch (error) {
                notice(errorText(error), true);
            } finally {
                submit.disabled = false;
            }
        });
        return;
    }

    button.addEventListener("click", async () => {
        if (!state || button.disabled) return;
        const selectedAction = action;
        if (
            selectedAction === "TRANSFER" &&
            !window.confirm(
                __("End your visit at {0} and check in at {1} now?", [
                    state.open_session.project_name || state.open_session.project,
                    state.project.project_name
                ])
            )
        ) {
            return;
        }

        setButtonLoading(true, __("Pinpointing location…"));
        try {
            const position = await getPreciseLocation();

            // Calculate server-synchronized timestamp
            // Eliminates client/server clock skew and ensures fix timestamp is strictly within valid window
            const clientNow = Date.now();
            const serverNowMs = clientNow + serverTimeOffset;
            const readingAgeMs = Math.max(0, clientNow - position.timestamp);
            const alignedCapturedAt = serverNowMs - Math.min(readingAgeMs, 5000);

            // Retain the same ID after a network failure so a successful request cannot be duplicated.
            const key = "site-attendance:" + state.employee.name + ":" + site + ":" + selectedAction;
            let requestId = sessionStorage.getItem(key);
            if (!requestId) {
                requestId = crypto.randomUUID();
                sessionStorage.setItem(key, requestId);
            }

            setButtonLoading(true, __("Saving attendance…"));

            const result = await call("attendance.record_attendance", {
                action: selectedAction,
                request_id: requestId,
                latitude: position.latitude,
                longitude: position.longitude,
                accuracy: position.accuracy,
                captured_at: alignedCapturedAt
            });

            sessionStorage.removeItem(key);
            notice(__("Saved at {0}.", [dateTime(result.saved_at)]));
            if (gpsHelpText) gpsHelpText.textContent = __("Location confirmed.");

            // Haptic vibration feedback on successful check-in
            if (navigator.vibrate) {
                try {
                    navigator.vibrate([40, 60, 40]);
                } catch (_) {}
            }

            render(result);
        } catch (error) {
            notice(error instanceof Error ? error.message : errorText(error), true);
            if (gpsHelpText) {
                gpsHelpText.textContent = __(
                    "Nothing is confirmed until a saved time appears. Retry if needed."
                );
            }
        } finally {
            setButtonLoading(false);
        }
    });

    retry.addEventListener("click", load);
    load();
});
