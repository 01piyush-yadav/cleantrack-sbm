// Shared CleanTrack utilities: CSRF token injection, toasts, and navbar mobile toggle

function getCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") : "";
}

async function apiFetch(url, options = {}) {
  const headers = options.headers ? { ...options.headers } : {};
  const method = (options.method || "GET").toUpperCase();
  if (method !== "GET" && method !== "HEAD") {
    headers["X-CSRFToken"] = getCsrfToken();
  }
  const response = await fetch(url, { ...options, headers });
  const contentType = response.headers.get("content-type") || "";
  let data = null;
  if (contentType.includes("application/json")) {
    data = await response.json();
  } else {
    data = { message: await response.text() };
  }
  if (!response.ok) {
    const errMsg = (data && (data.error || data.message)) || `Request failed (${response.status})`;
    throw new Error(errMsg);
  }
  return data;
}

function showToast(message, isError = false) {
  let stack = document.getElementById("toastContainer");
  if (!stack) {
    stack = document.createElement("div");
    stack.id = "toastContainer";
    stack.className = "toast-container";
    document.body.appendChild(stack);
  }
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.style.background = isError ? "#991b1b" : "#0f172a";
  toast.textContent = message;
  stack.appendChild(toast);
  setTimeout(() => toast.remove(), 4500);
}

document.addEventListener("DOMContentLoaded", () => {
  const toggleBtn = document.getElementById("navToggle");
  const navLinks = document.getElementById("navLinks");
  if (toggleBtn && navLinks) {
    toggleBtn.addEventListener("click", () => {
      navLinks.classList.toggle("open");
    });
  }
});
