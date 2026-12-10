// Admin Dashboard: Table search/filtering, edit modals, and fleet live location map

let adminMap = null;
let fleetMarkers = {};

function openEditBusModal(id, busNumber, capacity, routeId, status, driverId) {
    document.getElementById("editBusForm").action = `/admin/buses/${id}/edit`;
    document.getElementById("editBusNumber").value = busNumber;
    document.getElementById("editBusCapacity").value = capacity;
    document.getElementById("editBusRoute").value = routeId || "";
    document.getElementById("editBusStatus").value = status;
    document.getElementById("editBusDriver").value = driverId || "";
    openModal("editBusModal");
}

function openEditRouteModal(id, routeName, startPoint, endPoint, stopsNames, duration) {
    document.getElementById("editRouteForm").action = `/admin/routes/${id}/edit`;
    document.getElementById("editRouteName").value = routeName;
    document.getElementById("editRouteStart").value = startPoint;
    document.getElementById("editRouteEnd").value = endPoint;
    document.getElementById("editRouteStops").value = stopsNames || "";
    document.getElementById("editRouteDuration").value = duration;
    openModal("editRouteModal");
}

function openEditUserModal(id, username, role, fullName, email, phone, busId, stopName) {
    document.getElementById("editUserForm").action = `/admin/users/${id}/edit`;
    document.getElementById("editUserUsernameLabel").textContent = `${username} (${role})`;
    document.getElementById("editUserFullName").value = fullName || "";
    document.getElementById("editUserEmail").value = email || "";
    document.getElementById("editUserPhone").value = phone || "";
    document.getElementById("editUserBus").value = busId || "";
    document.getElementById("editUserStop").value = stopName || "";

    const isAdmin = role === "admin";
    document.getElementById("editUserBusGroup").style.display = isAdmin ? "none" : "block";
    document.getElementById("editUserStopGroup").style.display = role === "student" ? "block" : "none";
    openModal("editUserModal");
}

function filterTable(tableId, query, filterAttr, filterVal) {
    const rows = document.querySelectorAll(`#${tableId} tbody tr`);
    const q = (query || "").toLowerCase().trim();
    rows.forEach((row) => {
        const textMatch = !q || (row.getAttribute("data-search") || "").includes(q);
        const attrMatch = !filterVal || row.getAttribute(filterAttr) === filterVal;
        row.style.display = textMatch && attrMatch ? "" : "none";
    });
}

function initAdminFleetMap() {
    const el = document.getElementById("adminFleetMap");
    if (!el || adminMap) return;
    adminMap = L.map(el).setView([12.9716, 77.5946], 12);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
    }).addTo(adminMap);
}

async function refreshAdminLocations() {
    if (!adminMap) return;
    try {
        const data = await fetchJSON("/api/admin/locations");
        const bounds = [];
        data.buses.forEach((bus) => {
            if (bus.latitude == null || bus.longitude == null) return;
            const pos = [bus.latitude, bus.longitude];
            bounds.push(pos);
            const popup = `
                <strong>Bus ${bus.bus_number}</strong> (${bus.bus_status})<br>
                Route: ${bus.route_name || "Unassigned"}<br>
                Driver: ${bus.driver_name || "Unassigned"}<br>
                ${bus.is_demo ? "<em>Demonstration Coordinates</em>" : `Updated: ${bus.recorded_at}`}
            `;
            if (!fleetMarkers[bus.bus_id]) {
                fleetMarkers[bus.bus_id] = L.marker(pos, { icon: createBusIcon(bus.bus_number) })
                    .addTo(adminMap)
                    .bindPopup(popup);
            } else {
                fleetMarkers[bus.bus_id].setLatLng(pos).setPopupContent(popup);
            }
        });
        if (bounds.length > 0 && !adminMap._hasFitInitial) {
            adminMap.fitBounds(bounds, { padding: [40, 40], maxZoom: 14 });
            adminMap._hasFitInitial = true;
        }
    } catch (err) {
        console.error("Failed to fetch fleet locations:", err);
    }
}

document.addEventListener("DOMContentLoaded", () => {
    const busSearch = document.getElementById("busSearchInput");
    const busStatus = document.getElementById("busStatusFilter");
    if (busSearch && busStatus) {
        const runBusFilter = () => filterTable("busesTable", busSearch.value, "data-status", busStatus.value);
        busSearch.addEventListener("input", runBusFilter);
        busStatus.addEventListener("change", runBusFilter);
    }

    const userSearch = document.getElementById("userSearchInput");
    const userRole = document.getElementById("userRoleFilter");
    if (userSearch && userRole) {
        const runUserFilter = () => filterTable("usersTable", userSearch.value, "data-role", userRole.value);
        userSearch.addEventListener("input", runUserFilter);
        userRole.addEventListener("change", runUserFilter);
    }

    window.addEventListener("tabChanged", (e) => {
        if (e.detail.tab === "locations") {
            initAdminFleetMap();
            setTimeout(() => {
                if (adminMap) adminMap.invalidateSize();
                refreshAdminLocations();
            }, 150);
        }
    });

    const refreshBtn = document.getElementById("refreshAdminMapBtn");
    if (refreshBtn) refreshBtn.addEventListener("click", refreshAdminLocations);

    setInterval(() => {
        const locTab = document.getElementById("tab-locations");
        if (locTab && locTab.classList.contains("active")) {
            refreshAdminLocations();
        }
    }, 8000);
});

