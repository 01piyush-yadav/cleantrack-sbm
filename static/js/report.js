// Citizen Report Submission: GPS auto-capture, Leaflet pin drop, photo preview & AI submission

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("reportForm");
  const mapEl = document.getElementById("pickerMap");
  if (!form || !mapEl || typeof L === "undefined") return;

  const latInput = document.getElementById("latInput");
  const lngInput = document.getElementById("lngInput");
  const gpsBtn = document.getElementById("detectGpsBtn");
  const gpsStatus = document.getElementById("gpsStatus");
  const imageInput = document.getElementById("imageInput");
  const imagePreview = document.getElementById("imagePreview");
  const resultBox = document.getElementById("submissionResult");
  const submitBtn = document.getElementById("submitReportBtn");

  // Default Patna / NIT Patna Ashok Rajpath center
  const defaultLat = 25.6207;
  const defaultLng = 85.172;
  latInput.value = defaultLat.toFixed(6);
  lngInput.value = defaultLng.toFixed(6);

  const map = L.map("pickerMap").setView([defaultLat, defaultLng], 15);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(map);

  const pin = L.marker([defaultLat, defaultLng], { draggable: true }).addTo(map);

  function setCoords(lat, lng, label) {
    latInput.value = Number(lat).toFixed(6);
    lngInput.value = Number(lng).toFixed(6);
    pin.setLatLng([lat, lng]);
    map.panTo([lat, lng]);
    if (gpsStatus && label) {
      gpsStatus.textContent = label;
    }
  }

  pin.on("dragend", () => {
    const pos = pin.getLatLng();
    setCoords(pos.lat, pos.lng, `Pin set to ${pos.lat.toFixed(5)}, ${pos.lng.toFixed(5)}`);
  });

  map.on("click", (e) => {
    setCoords(e.latlng.lat, e.latlng.lng, `Pin dropped at ${e.latlng.lat.toFixed(5)}, ${e.latlng.lng.toFixed(5)}`);
  });

  function captureGps() {
    if (!navigator.geolocation) {
      gpsStatus.textContent = "Browser geolocation unavailable. Tap map to drop pin.";
      return;
    }
    gpsStatus.textContent = "Capturing GPS coordinates...";
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setCoords(
          pos.coords.latitude,
          pos.coords.longitude,
          `GPS locked (±${Math.round(pos.coords.accuracy)}m). Drag pin to fine-tune.`
        );
      },
      () => {
        gpsStatus.textContent = "GPS permission denied or unavailable. Tap the map to place the pin.";
      },
      { enableHighAccuracy: true, timeout: 8000 }
    );
  }

  if (gpsBtn) {
    gpsBtn.addEventListener("click", captureGps);
  }
  captureGps();

  if (imageInput && imagePreview) {
    imageInput.addEventListener("change", () => {
      const file = imageInput.files[0];
      if (!file) {
        imagePreview.style.display = "none";
        return;
      }
      if (file.size > 5 * 1024 * 1024) {
        showToast("Image must be 5 MB or smaller.", true);
        imageInput.value = "";
        imagePreview.style.display = "none";
        return;
      }
      const reader = new FileReader();
      reader.onload = (ev) => {
        imagePreview.src = ev.target.result;
        imagePreview.style.display = "block";
      };
      reader.readAsDataURL(file);
    });
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!imageInput.files.length) {
      showToast("Please select or capture a photo.", true);
      return;
    }
    submitBtn.disabled = true;
    submitBtn.textContent = "Analyzing with AI & Submitting...";

    try {
      const fd = new FormData(form);
      const data = await apiFetch("/api/reports", {
        method: "POST",
        body: fd,
      });

      const rep = data.report;
      const ai = data.ai;
      const confPct = Math.round((ai.confidence || 0) * 100);
      resultBox.style.display = "block";
      resultBox.innerHTML = `
        <div class="alert ${ai.needs_review ? "alert-info" : "alert-success"}">
          <strong>Report #${rep.id} Submitted!</strong><br/>
          Ward: <b>${rep.ward_name}</b> · Status: <b>${rep.status}</b><br/>
          AI Prediction: <b>${ai.label}</b> (${confPct}% confidence, mode: <code>${ai.mode}</code>)
          ${ai.needs_review ? "<br/>Flagged for Admin manual verification because confidence &lt; 60%." : ""}
          <div style="margin-top:8px">
            <a href="/my-reports" class="btn btn-primary btn-sm">Track in My Reports</a>
            <a href="/" class="btn btn-secondary btn-sm">View Live Map</a>
          </div>
        </div>
      `;
      showToast(`Report #${rep.id} verified: ${ai.label} (${confPct}%)`);
      form.reset();
      imagePreview.style.display = "none";
      latInput.value = defaultLat.toFixed(6);
      lngInput.value = defaultLng.toFixed(6);
    } catch (err) {
      showToast(err.message, true);
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "Submit Cleanliness Report";
    }
  });
});
