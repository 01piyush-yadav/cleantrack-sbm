// Live Cleanliness Map (Home Page) using Leaflet.js

document.addEventListener("DOMContentLoaded", async () => {
  const mapEl = document.getElementById("liveMap");
  if (!mapEl || typeof L === "undefined") return;

  const map = L.map("liveMap").setView([25.616, 85.162], 13);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(map);

  const wardLayer = L.layerGroup().addTo(map);
  const hotspotLayer = L.layerGroup().addTo(map);
  const reportLayer = L.layerGroup().addTo(map);

  const toggleWards = document.getElementById("toggleWards");
  const toggleHotspots = document.getElementById("toggleHotspots");
  const toggleReports = document.getElementById("toggleReports");
  const statusFilter = document.getElementById("mapStatusFilter");

  let cachedReports = [];

  function bandDashPattern(score) {
    if (score >= 80) return null; // solid
    if (score >= 60) return "8, 4";
    if (score >= 40) return "4, 4";
    return "2, 5";
  }

  async function loadWards() {
    wardLayer.clearLayers();
    try {
      const data = await apiFetch("/api/wards/scores");
      const bounds = [];
      (data.wards || []).forEach((w) => {
        if (!w.boundary) return;
        const geo = L.geoJSON(w.boundary, {
          style: {
            color: w.band.hex,
            weight: 2.5,
            dashArray: bandDashPattern(w.score),
            fillColor: w.band.hex,
            fillOpacity: 0.22,
          },
        });
        geo.bindPopup(
          `<div style="min-width:200px">
            <strong>${w.name}</strong> (${w.city})<br/>
            <span class="band-badge ${w.band.badge_class}">${w.band.symbol} ${w.score} — ${w.band.label} (${w.band.color_name})</span>
            <hr style="margin:6px 0;border:none;border-top:1px solid #e2e8f0"/>
            <small>Image Score: <b>${w.image_score}</b><br/>
            Complaint Score: <b>${w.complaint_score}</b><br/>
            Resolution Score: <b>${w.resolution_score}</b><br/>
            Open Reports: <b>${w.open_reports}</b> / Total: <b>${w.total_reports}</b></small>
          </div>`
        );
        geo.bindTooltip(`${w.name}: ${w.score} (${w.band.label})`, { sticky: true });
        geo.addTo(wardLayer);
        try {
          bounds.push(geo.getBounds());
        } catch (e) {}
      });
      if (bounds.length > 0) {
        const combined = bounds[0];
        bounds.slice(1).forEach((b) => combined.extend(b));
        map.fitBounds(combined, { padding: [24, 24] });
      }
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function loadHotspots() {
    hotspotLayer.clearLayers();
    try {
      const data = await apiFetch("/api/hotspots");
      (data.hotspots || []).forEach((h) => {
        const circle = L.circle([h.centre_lat, h.centre_lng], {
          radius: h.radius_m || 100,
          color: "#b91c1c",
          weight: 2.5,
          dashArray: "5, 5",
          fillColor: "#ef4444",
          fillOpacity: 0.28,
        });
        circle.bindPopup(
          `<strong>■ Active Hotspot Cluster</strong><br/>
           Reports clustered: <b>${h.report_count}</b><br/>
           Radius: <b>${h.radius_m} m</b><br/>
           <small>Detected via DBSCAN (100m Haversine)</small>`
        );
        circle.addTo(hotspotLayer);
      });
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function renderReports() {
    reportLayer.clearLayers();
    const filterVal = statusFilter ? statusFilter.value : "all";
    const statusColor = {
      Submitted: "#0284c7",
      "Verified by AI": "#7c3aed",
      Assigned: "#d97706",
      "In Progress": "#ea580c",
      Resolved: "#15803d",
    };
    cachedReports
      .filter((r) => filterVal === "all" || r.status === filterVal)
      .forEach((r) => {
        const marker = L.circleMarker([r.lat, r.lng], {
          radius: 7,
          color: "#ffffff",
          weight: 2,
          fillColor: statusColor[r.status] || "#334155",
          fillOpacity: 0.92,
        });
        const confPct = r.ai_confidence !== null ? `${Math.round(r.ai_confidence * 100)}%` : "N/A";
        marker.bindPopup(
          `<div style="min-width:210px">
            <strong>Report #${r.id}</strong> · ${r.ward_name}<br/>
            <img src="${r.image_path}" alt="Report photo" style="width:100%;max-height:110px;object-fit:cover;border-radius:6px;margin:6px 0"/>
            <div><b>AI:</b> ${r.ai_label || r.category} (${confPct})</div>
            <div><b>Status:</b> ${r.status}</div>
            ${r.description ? `<small>${r.description}</small>` : ""}
          </div>`
        );
        marker.addTo(reportLayer);
      });
  }

  async function loadReports() {
    try {
      const data = await apiFetch("/api/reports");
      cachedReports = data.reports || [];
      renderReports();
    } catch (err) {
      showToast(err.message, true);
    }
  }

  if (toggleWards) {
    toggleWards.addEventListener("change", () => {
      if (toggleWards.checked) map.addLayer(wardLayer);
      else map.removeLayer(wardLayer);
    });
  }
  if (toggleHotspots) {
    toggleHotspots.addEventListener("change", () => {
      if (toggleHotspots.checked) map.addLayer(hotspotLayer);
      else map.removeLayer(hotspotLayer);
    });
  }
  if (toggleReports) {
    toggleReports.addEventListener("change", () => {
      if (toggleReports.checked) map.addLayer(reportLayer);
      else map.removeLayer(reportLayer);
    });
  }
  if (statusFilter) {
    statusFilter.addEventListener("change", renderReports);
  }

  await Promise.all([loadWards(), loadHotspots(), loadReports()]);
});
