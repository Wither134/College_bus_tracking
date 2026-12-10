// Student Dashboard: Live bus tracking map polling & notification read actions

let overviewMap = null;
let fullMap = null;
let overviewMarker = null;
let fullMarker = null;
let routeDrawn = false;

function initStudentMaps() {
    const defaultCenter = [12.9716, 77.5946];
    const overviewEl = document.getElementById("studentOverviewMap");
    const fullEl = document.getElementById("studentFullMap");

    if (overviewEl && !overviewMap) {
        overviewMap = L.map(overviewEl).setView(defaultCenter, 13);
        L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
            attribution: "&copy; OpenStreetMap contributors",
        }).addTo(overviewMap);
    }

    if (fullEl && !fullMap) {
        fullMap = L.map(fullEl).setView(defaultCenter, 13);
        L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
            attribution: "&copy; OpenStreetMap contributors",
        }).addTo(fullMap);
    }
}

function drawRouteOnMap(map, stops) {
    if (!map || !stops || !stops.length) return;
    const coords = stops.filter((s) => s.lat != null && s.lng != null).map((s) => [s.lat, s.lng]);
    if (coords.length > 1) {
        L.polyline(coords, { color: "#0B3158", weight: 4, opacity: 0.75, dashArray: "6,6" }).addTo(map);
    }
    stops.forEach((s) => {
        if (s.lat != null && s.lng != null) {
            L.circleMarker([s.lat, s.lng], {
                radius: 6,
                color: "#0B3158",
                fillColor: "#FFC928",
                fillOpacity: 1,
                weight: 2,
            })
                .bindPopup(`<strong>Stop:</strong> ${s.name}`)
                .addTo(map);
        }
    });
}

async function refreshStudentBusStatus() {
    try {
        const data = await fetchJSON("/api/student/bus-status");
        const badge = document.getElementById("sidebarUnreadBadge");
        if (badge) {
            badge.textContent = data.unread_count;
            badge.style.display = data.unread_count > 0 ? "inline-block" : "none";
        }

        if (!data.assigned) return;

        const etaEl = document.getElementById("etaValue");
        if (etaEl) etaEl.textContent = data.eta_text;

        const tripBadge = document.getElementById("tripLiveBadge");
        if (tripBadge) {
            tripBadge.className = `badge ${data.trip_active ? "badge-active" : "badge-available"}`;
            tripBadge.innerHTML = `<i class="fa-solid fa-circle"></i> ${data.trip_active ? "Trip Active" : data.bus_status}`;
        }

        if (!routeDrawn && data.stops && data.stops.length) {
            drawRouteOnMap(overviewMap, data.stops);
            drawRouteOnMap(fullMap, data.stops);
            routeDrawn = true;
        }

        const sourceBadge = document.getElementById("locationSourceBadge");
        const caption = document.getElementById("studentMapCaption");

        if (data.location) {
            const { latitude, longitude, is_demo, recorded_at } = data.location;
            const pos = [latitude, longitude];
            const popupHtml = `<strong>Bus ${data.bus_number}</strong><br>${data.trip_active ? "On Route (Live)" : data.bus_status}${is_demo ? "<br><em>Demonstration Coordinates</em>" : ""}`;

            if (sourceBadge) {
                sourceBadge.style.display = is_demo ? "inline-flex" : "none";
            }
            if (caption) {
                caption.textContent = is_demo
                    ? `Showing demonstration coordinates (${latitude.toFixed(4)}, ${longitude.toFixed(4)}). Live GPS will appear once the driver starts a trip.`
                    : `Live GPS updated at ${recorded_at} (${latitude.toFixed(5)}, ${longitude.toFixed(5)})`;
            }

            if (overviewMap) {
                if (!overviewMarker) {
                    overviewMarker = L.marker(pos, { icon: createBusIcon(data.bus_number) }).addTo(overviewMap);
                } else {
                    overviewMarker.setLatLng(pos);
                }
                overviewMarker.bindPopup(popupHtml);
                overviewMap.setView(pos, 14);
            }

            if (fullMap) {
                if (!fullMarker) {
                    fullMarker = L.marker(pos, { icon: createBusIcon(data.bus_number) }).addTo(fullMap);
                } else {
                    fullMarker.setLatLng(pos);
                }
                fullMarker.bindPopup(popupHtml);
                fullMap.setView(pos, 14);
            }
        } else if (caption) {
            caption.textContent = "Waiting for driver to share GPS location.";
        }
    } catch (err) {
        console.error("Error refreshing bus status:", err);
    }
}

document.addEventListener("DOMContentLoaded", () => {
    initStudentMaps();
    refreshStudentBusStatus();
    setInterval(refreshStudentBusStatus, 6000);

    window.addEventListener("tabChanged", (e) => {
        if (e.detail.tab === "overview" && overviewMap) {
            setTimeout(() => overviewMap.invalidateSize(), 150);
        }
        if (e.detail.tab === "track" && fullMap) {
            setTimeout(() => fullMap.invalidateSize(), 150);
        }
    });

    const refreshBtn = document.getElementById("refreshStudentMapBtn");
    if (refreshBtn) refreshBtn.addEventListener("click", refreshStudentBusStatus);

    document.querySelectorAll(".mark-read-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
            const id = btn.getAttribute("data-id");
            await fetchJSON(`/api/notifications/${id}/read`, { method: "POST" });
            const item = btn.closest(".notif-item");
            if (item) item.classList.remove("unread");
            btn.outerHTML = '<span class="badge badge-available">Read</span>';
            refreshStudentBusStatus();
        });
    });

    const markAllBtn = document.getElementById("markAllReadBtn");
    if (markAllBtn) {
        markAllBtn.addEventListener("click", async () => {
            await fetchJSON("/api/notifications/read-all", { method: "POST" });
            document.querySelectorAll("#fullNotifList .notif-item").forEach((el) => el.classList.remove("unread"));
            document.querySelectorAll(".mark-read-btn").forEach((b) => {
                b.outerHTML = '<span class="badge badge-available">Read</span>';
            });
            refreshStudentBusStatus();
        });
    }
});

