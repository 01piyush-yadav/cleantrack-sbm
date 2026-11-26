// Admin Dashboard: Chart.js trends (7/30/90 days), Ward Drill-Down, Task Assignment, AI Reviews & Management

let trendChart = null;
let categoryChart = null;

async function loadAnalytics(days = 30) {
  const trendCanvas = document.getElementById("trendChart");
  const catCanvas = document.getElementById("categoryChart");
  if (!trendCanvas || !catCanvas || typeof Chart === "undefined") return;

  try {
    const data = await apiFetch(`/api/analytics/summary?days=${days}`);

    if (trendChart) trendChart.destroy();
    trendChart = new Chart(trendCanvas.getContext("2d"), {
      type: "line",
      data: {
        labels: data.trend_labels,
        datasets: [
          {
            label: "Reports Submitted",
            data: data.trend_submitted,
            borderColor: "#0284c7",
            backgroundColor: "rgba(2, 132, 199, 0.14)",
            fill: true,
            tension: 0.25,
          },
          {
            label: "Reports Resolved",
            data: data.trend_resolved,
            borderColor: "#15803d",
            backgroundColor: "rgba(21, 128, 61, 0.14)",
            fill: true,
            tension: 0.25,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom" } },
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });

    if (categoryChart) categoryChart.destroy();
    const cats = data.category_counts || {};
    categoryChart = new Chart(catCanvas.getContext("2d"), {
      type: "doughnut",
      data: {
        labels: ["Clean", "Litter", "Overflowing Bin", "Garbage Dump"],
        datasets: [
          {
            data: [
              cats.clean || 0,
              cats.litter || 0,
              cats.overflowing_bin || 0,
              cats.garbage_dump || 0,
            ],
            backgroundColor: ["#15803d", "#d97706", "#ea580c", "#b91c1c"],
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom" } },
      },
    });
  } catch (err) {
    showToast(err.message, true);
  }
}

async function openWardDrilldown(wardId, wardName) {
  const modal = document.getElementById("wardModal");
  const title = document.getElementById("wardModalTitle");
  const body = document.getElementById("wardModalBody");
  if (!modal || !body) return;

  title.textContent = `Ward Drill-Down: ${wardName}`;
  body.innerHTML = "<p>Loading ward metrics and reports...</p>";
  modal.classList.add("open");

  try {
    const [scoresData, reportsData] = await Promise.all([
      apiFetch("/api/wards/scores"),
      apiFetch(`/api/reports?ward_id=${wardId}`),
    ]);
    const ward = (scoresData.wards || []).find((w) => w.id === wardId);
    const reps = reportsData.reports || [];

    const scoreHtml = ward
      ? `<div class="grid grid-4" style="margin-bottom:1rem">
          <div class="kpi-card"><div class="kpi-label">CI Score</div><div class="kpi-value">${ward.score}</div><span class="band-badge ${ward.band.badge_class}">${ward.band.symbol} ${ward.band.label} (${ward.band.color_name})</span></div>
          <div class="kpi-card"><div class="kpi-label">Image Score</div><div class="kpi-value">${ward.image_score}</div></div>
          <div class="kpi-card"><div class="kpi-label">Complaint Score</div><div class="kpi-value">${ward.complaint_score}</div></div>
          <div class="kpi-card"><div class="kpi-label">Resolution Score</div><div class="kpi-value">${ward.resolution_score}</div></div>
        </div>`
      : "";

    const rowsHtml = reps.length
      ? reps
          .slice(0, 15)
          .map(
            (r) => `<tr>
              <td>#${r.id}</td>
              <td><img src="${r.image_path}" class="thumb-img" alt="report"/></td>
              <td>${r.ai_label || r.category} (${r.ai_confidence ? Math.round(r.ai_confidence * 100) + "%" : "N/A"})</td>
              <td>${r.status}</td>
              <td>${r.created_at ? r.created_at.slice(0, 10) : ""}</td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="5">No reports recorded in this ward yet.</td></tr>`;

    body.innerHTML = `${scoreHtml}
      <h4>Recent Reports (${reps.length})</h4>
      <div class="table-wrap">
        <table>
          <thead><tr><th>ID</th><th>Photo</th><th>AI Class</th><th>Status</th><th>Date</th></tr></thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>`;
  } catch (err) {
    body.innerHTML = `<div class="alert alert-error">${err.message}</div>`;
  }
}

function closeWardModal() {
  const modal = document.getElementById("wardModal");
  if (modal) modal.classList.remove("open");
}

function openEditUserModal(id, name, email, phone, role) {
  const modal = document.getElementById("editUserModal");
  if (!modal) return;
  document.getElementById("editUserId").value = id;
  document.getElementById("editUserName").value = name || "";
  document.getElementById("editUserEmail").value = email || "";
  document.getElementById("editUserPhone").value = phone || "";
  document.getElementById("editUserRole").value = role || "citizen";
  document.getElementById("editUserPassword").value = "";
  modal.classList.add("open");
}

function closeEditUserModal() {
  const modal = document.getElementById("editUserModal");
  if (modal) modal.classList.remove("open");
}

async function assignTaskFromRow(reportId) {
  const workerSelect = document.getElementById(`workerSel_${reportId}`);
  const prioritySelect = document.getElementById(`prioSel_${reportId}`);
  if (!workerSelect || !workerSelect.value) {
    showToast("Select a sanitation worker first.", true);
    return;
  }
  try {
    await apiFetch("/api/tasks/assign", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        report_id: reportId,
        assigned_to: Number(workerSelect.value),
        priority: prioritySelect ? prioritySelect.value : "Medium",
        due_hours: prioritySelect && prioritySelect.value === "Critical" ? 12 : 24,
      }),
    });
    showToast(`Report #${reportId} assigned!`);
    setTimeout(() => window.location.reload(), 650);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function reviewLowConfidence(reportId, action) {
  const labelSel = document.getElementById(`reviewLabel_${reportId}`);
  try {
    await apiFetch(`/api/admin/reviews/report/${reportId}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ai_label: labelSel ? labelSel.value : "litter",
        action,
      }),
    });
    showToast(`Report #${reportId} review saved.`);
    setTimeout(() => window.location.reload(), 650);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function reviewPendingTask(taskId, decision) {
  try {
    await apiFetch(`/api/admin/reviews/task/${taskId}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision }),
    });
    showToast(`Task #${taskId} ${decision}d.`);
    setTimeout(() => window.location.reload(), 650);
  } catch (err) {
    showToast(err.message, true);
  }
}

async function recomputeAll() {
  try {
    const res = await apiFetch("/api/admin/recompute", { method: "POST" });
    showToast(res.message);
    setTimeout(() => window.location.reload(), 700);
  } catch (err) {
    showToast(err.message, true);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const rangeSel = document.getElementById("analyticsDays");
  if (rangeSel) {
    loadAnalytics(Number(rangeSel.value));
    rangeSel.addEventListener("change", () => loadAnalytics(Number(rangeSel.value)));
  }

  const addUserForm = document.getElementById("adminAddUserForm");
  if (addUserForm) {
    addUserForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(addUserForm);
      try {
        await apiFetch("/api/admin/users", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(Object.fromEntries(fd.entries())),
        });
        showToast("User saved.");
        setTimeout(() => window.location.reload(), 650);
      } catch (err) {
        showToast(err.message, true);
      }
    });
  }

  const editUserForm = document.getElementById("adminEditUserForm");
  if (editUserForm) {
    editUserForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(editUserForm);
      const payload = Object.fromEntries(fd.entries());
      if (!payload.password) delete payload.password;
      try {
        const res = await apiFetch("/api/admin/users", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        showToast(res.message || "Member details updated.");
        closeEditUserModal();
        setTimeout(() => window.location.reload(), 650);
      } catch (err) {
        showToast(err.message, true);
      }
    });
  }

  const addWardForm = document.getElementById("adminAddWardForm");
  if (addWardForm) {
    addWardForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(addWardForm);
      try {
        await apiFetch("/api/wards", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(Object.fromEntries(fd.entries())),
        });
        showToast("Ward saved.");
        setTimeout(() => window.location.reload(), 650);
      } catch (err) {
        showToast(err.message, true);
      }
    });
  }
});
