// Driver Dashboard: Trip start/end, browser Geolocation API, and live map updates

let driverMap = null;
let driverMarker = null;
let gpsIntervalId = null;

function showDriverAlert(message, type = "info") {
    const container = document.getElementById("driverAlertContainer");
    if (!container) return;
    container.innerHTML = `<div class="alert alert-${type}"><i class="fa-solid fa-circle-info"></i> ${message}</div>`;
}

function initDriverMap() {
    const cfg = window.DRIVER_CONFIG || {};
    if (!cfg.hasAssignment) return;

    const mapEl = document.getElementById("driverMap");
    if (!mapEl) return;

    const initialPos = cfg.latestLocation
        ? [cfg.latestLocation.latitude, cfg.latestLocation.longitude]
        : [12.9716, 77.5946];

    driverMap = L.map(mapEl).setView(initialPos, 14);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
    }).addTo(driverMap);

    // Draw route stops if available
    if (cfg.stops && cfg.stops.length) {
        const coords = cfg.stops.filter((s) => s.lat != null && s.lng != null).map((s) => [s.lat, s.lng]);
        if (coords.length > 1) {
            L.polyline(coords, { color: "#0B3158", weight: 4, opacity: 0.7, dashArray: "6,6" }).addTo(driverMap);
        }
        cfg.stops.forEach((s) => {
            if (s.lat != null && s.lng != null) {
                L.circleMarker([s.lat, s.lng], {
                    radius: 5,
                    color: "#0B3158",
                    fillColor: "#FFC928",
                    fillOpacity: 1,
                }).bindPopup(`Stop: ${s.name}`).addTo(driverMap);
            }
        });
    }

    if (cfg.latestLocation) {
        driverMarker = L.marker(initialPos, { icon: createBusIcon(cfg.busNumber) })
            .addTo(driverMap)
            .bindPopup(`<strong>Bus ${cfg.busNumber}</strong>`);
    }
}

function updateDriverMarker(lat, lng) {
    const cfg = window.DRIVER_CONFIG || {};
    if (!driverMap) return;
    const pos = [lat, lng];
    if (!driverMarker) {
        driverMarker = L.marker(pos, { icon: createBusIcon(cfg.busNumber) }).addTo(driverMap);
    } else {
        driverMarker.setLatLng(pos);
    }
    driverMarker.bindPopup(`<strong>Bus ${cfg.busNumber}</strong><br>Live GPS Position`).openPopup();
    driverMap.setView(pos, 15);
}

function getCurrentPositionPromise() {
    return new Promise((resolve, reject) => {
        if (!navigator.geolocation) {
            reject(new Error("Geolocation is not supported by your browser."));
            return;
        }
        navigator.geolocation.getCurrentPosition(resolve, reject, {
            enableHighAccuracy: true,
            timeout: 10000,
            maximumAge: 5000,
        });
    });
}

function formatGeoError(err) {
    if (!err) return "Unable to access GPS.";
    if (err.code === 1) return "GPS permission denied. Please allow location access in your browser settings.";
    if (err.code === 2) return "Location unavailable. Please check your device GPS or network.";
    if (err.code === 3) return "GPS request timed out. Please try again.";
    return err.message || "Location error occurred.";
}

async function sendCurrentGps(silent = false) {
    try {
        const position = await getCurrentPositionPromise();
        const lat = position.coords.latitude;
        const lng = position.coords.longitude;
        const speedKmh = position.coords.speed ? position.coords.speed * 3.6 : 0;

        await fetchJSON("/api/driver/location", {
            method: "POST",
            body: JSON.stringify({ latitude: lat, longitude: lng, speed: speedKmh }),
        });

        updateDriverMarker(lat, lng);
        const statusEl = document.getElementById("gpsStatusText");
        if (statusEl) {
            statusEl.textContent = `Live GPS shared: ${lat.toFixed(5)}, ${lng.toFixed(5)} (${new Date().toLocaleTimeString()})`;
        }
        const badge = document.getElementById("driverLocBadge");
        if (badge) {
            badge.className = "badge badge-active";
            badge.textContent = "Live GPS Active";
        }
        if (!silent) showDriverAlert("Location updated successfully!", "success");
    } catch (err) {
        showDriverAlert(formatGeoError(err), "warning");
    }
}

function setTripUiState(isActive) {
    const box = document.getElementById("tripStatusBox");
    const dot = document.getElementById("tripStatusDot");
    const text = document.getElementById("tripStatusText");
    const startBtn = document.getElementById("startTripBtn");
    const endBtn = document.getElementById("endTripBtn");

    if (box) box.classList.toggle("active", isActive);
    if (dot) dot.classList.toggle("active", isActive);
    if (text) text.textContent = isActive ? "Active" : "Completed";
    if (startBtn) startBtn.style.display = isActive ? "none" : "inline-flex";
    if (endBtn) endBtn.style.display = isActive ? "inline-flex" : "none";
}

function startGpsPolling() {
    stopGpsPolling();
    sendCurrentGps(true);
    gpsIntervalId = setInterval(() => sendCurrentGps(true), 10000);
}

function stopGpsPolling() {
    if (gpsIntervalId) {
        clearInterval(gpsIntervalId);
        gpsIntervalId = null;
    }
}

document.addEventListener("DOMContentLoaded", () => {
    initDriverMap();
    const cfg = window.DRIVER_CONFIG || {};
    if (cfg.hasAssignment && cfg.tripActive) {
        startGpsPolling();
    }

    const startBtn = document.getElementById("startTripBtn");
    const endBtn = document.getElementById("endTripBtn");
    const shareBtn = document.getElementById("shareLocationBtn");

    if (startBtn) {
        startBtn.addEventListener("click", async () => {
            startBtn.disabled = true;
            let coords = {};
            try {
                const pos = await getCurrentPositionPromise();
                coords = {
                    latitude: pos.coords.latitude,
                    longitude: pos.coords.longitude,
                    speed: pos.coords.speed ? pos.coords.speed * 3.6 : 0,
                };
                updateDriverMarker(coords.latitude, coords.longitude);
            } catch (geoErr) {
                showDriverAlert(formatGeoError(geoErr) + " Trip started without initial GPS fix.", "warning");
            }

            try {
                await fetchJSON("/api/driver/trip/start", {
                    method: "POST",
                    body: JSON.stringify(coords),
                });
                setTripUiState(true);
                startGpsPolling();
                showDriverAlert("Trip started! Students have been notified.", "success");
            } catch (err) {
                showDriverAlert(err.message, "danger");
            } finally {
                startBtn.disabled = false;
            }
        });
    }

    if (endBtn) {
        endBtn.addEventListener("click", async () => {
            endBtn.disabled = true;
            try {
                await fetchJSON("/api/driver/trip/end", { method: "POST", body: "{}" });
                stopGpsPolling();
                setTripUiState(false);
                showDriverAlert("Trip ended and marked as Completed.", "info");
            } catch (err) {
                showDriverAlert(err.message, "danger");
            } finally {
                endBtn.disabled = false;
            }
        });
    }

    if (shareBtn) {
        shareBtn.addEventListener("click", () => sendCurrentGps(false));
    }
});

