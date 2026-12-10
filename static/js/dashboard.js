// Shared dashboard utilities: CSRF fetch, sidebar navigation, modals, and Leaflet bus icon

function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
}

async function fetchJSON(url, options = {}) {
    const headers = Object.assign(
        {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
        },
        options.headers || {}
    );
    const resp = await fetch(url, Object.assign({}, options, { headers }));
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
        throw new Error(data.error || `Request failed (${resp.status})`);
    }
    return data;
}

function createBusIcon(label = "Bus") {
    return L.divIcon({
        className: "custom-bus-marker",
        html: `<div style="background:#0B3158;color:#FFC928;border:2px solid #FFFFFF;border-radius:999px;padding:4px 9px;font-weight:700;font-size:12px;white-space:nowrap;box-shadow:0 3px 8px rgba(0,0,0,0.3);display:inline-flex;align-items:center;gap:5px;"><i class="fa-solid fa-bus"></i> ${label}</div>`,
        iconSize: [70, 28],
        iconAnchor: [35, 14],
    });
}

function switchTab(tabName) {
    document.querySelectorAll(".tab-section").forEach((sec) => {
        sec.classList.toggle("active", sec.id === `tab-${tabName}`);
    });
    document.querySelectorAll(".sidebar-link[data-tab]").forEach((btn) => {
        btn.classList.toggle("active", btn.getAttribute("data-tab") === tabName);
    });
    const sidebar = document.getElementById("sidebar");
    if (sidebar) sidebar.classList.remove("open");

    // Trigger Leaflet resize when switching to a tab containing a map
    window.dispatchEvent(new CustomEvent("tabChanged", { detail: { tab: tabName } }));
}

function openModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.add("open");
}

function closeModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.remove("open");
}

document.addEventListener("DOMContentLoaded", () => {
    const toggleBtn = document.getElementById("sidebarToggle");
    const sidebar = document.getElementById("sidebar");
    if (toggleBtn && sidebar) {
        toggleBtn.addEventListener("click", () => sidebar.classList.toggle("open"));
    }

    document.querySelectorAll(".sidebar-link[data-tab]").forEach((btn) => {
        btn.addEventListener("click", () => switchTab(btn.getAttribute("data-tab")));
    });

    // Support URL hash navigation (e.g. /admin/dashboard#buses)
    if (window.location.hash) {
        const target = window.location.hash.replace("#", "");
        if (document.getElementById(`tab-${target}`)) {
            switchTab(target);
        }
    }

    // Close modals on backdrop click
    document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
        backdrop.addEventListener("click", (e) => {
            if (e.target === backdrop) backdrop.classList.remove("open");
        });
    });
});

