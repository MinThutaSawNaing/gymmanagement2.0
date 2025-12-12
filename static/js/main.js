// --- Global API Helper ---
async function apiCall(endpoint, options = {}) {
  const url = `/api${endpoint}`;
  const defaultOptions = {
    headers: { "Content-Type": "application/json" },
  };
  const response = await fetch(url, { ...defaultOptions, ...options });
  const data = await response.json();

  if (!response.ok) {
    // Throw a more detailed error object
    const error = new Error(data.error || "An unknown server error occurred.");
    error.status = response.status;
    throw error;
  }
  return data;
}

// --- UI Helpers ---
function showLoading(elementId, text = "Loading...") {
  const el = document.getElementById(elementId);
  if (el) el.textContent = text;
}

function hideLoading(elementId, originalText = "") {
  const el = document.getElementById(elementId);
  if (el) el.textContent = originalText;
}

function showAlert(message, type = "success") {
  // Simple alert for now, can be replaced with a toast notification library
  alert(`${type.toUpperCase()}: ${message}`);
}

// --- Navigation Logic (Common to all dashboards) ---
function initializeNavigation() {
  const navItems = document.querySelectorAll(".nav-item");
  const sections = document.querySelectorAll(".content-section");

  navItems.forEach((item) => {
    item.addEventListener("click", () => {
      const targetSectionId = item.dataset.section;
      if (!targetSectionId) return;

      navItems.forEach((nav) => nav.classList.remove("active"));
      sections.forEach((sec) => sec.classList.remove("active"));
      item.classList.add("active");
      const targetSection = document.getElementById(targetSectionId);
      if (targetSection) {
        targetSection.classList.add("active");
      }

      // Custom event for pages to listen to
      document.dispatchEvent(
        new CustomEvent("sectionChanged", {
          detail: { sectionId: targetSectionId },
        })
      );
    });
  });
}

// --- QR Code Scanner Logic (Common to User/Trainer dashboards) ---
let html5QrCode = null; // Use the more powerful class
let isScanning = false;

function initializeScanner(onScanSuccessCallback) {
  const startBtn = document.getElementById("start-scan-btn");
  const stopBtn = document.getElementById("stop-scan-btn");
  const resultDiv = document.getElementById("scan-result");
  const readerDiv = document.getElementById("qr-reader");

  if (!startBtn || !stopBtn || !readerDiv) return;

  // Set up button listeners
  startBtn.addEventListener("click", () =>
    startScanning(onScanSuccessCallback)
  );
  stopBtn.addEventListener("click", stopScanning);
}

function startScanning(onScanSuccessCallback) {
  const startBtn = document.getElementById("start-scan-btn");
  const stopBtn = document.getElementById("stop-scan-btn");
  const resultDiv = document.getElementById("scan-result");
  const readerDiv = document.getElementById("qr-reader");

  if (isScanning) {
    console.log("Scanner is already running.");
    return;
  }

  html5QrCode = new Html5Qrcode("qr-reader", {
    formatsToSupport: [0, 1, 2, 3, 4], // 0,1,2,3,4 are QR_CODE, AZTEC, CODABAR, etc.
    verbose: true,
  });

  const config = {
    fps: 10,
    qrbox: { width: 250, height: 250 },
    aspectRatio: 1.0,
  };

  html5QrCode
    .start({ facingMode: "environment" }, config)
    .then(() => {
      isScanning = true;
      startBtn.disabled = true;
      stopBtn.disabled = false;
      resultDiv.textContent = "Camera started. Point it at a QR code.";
      resultDiv.style.color = "var(--success-color)";
    })
    .catch((err) => {
      console.error(`Unable to start scanning: ${err}`);
      resultDiv.textContent = `Error starting camera: ${err}`;
      resultDiv.style.color = "var(--danger-color)";
      // Keep buttons enabled on error so user can try again
      startBtn.disabled = false;
      stopBtn.disabled = true;
    });

  // This is the continuous scan callback
  html5QrCode.onScanSuccess(onScanSuccessCallback);
}

function stopScanning() {
  const startBtn = document.getElementById("start-scan-btn");
  const stopBtn = document.getElementById("stop-scan-btn");
  const resultDiv = document.getElementById("scan-result");

  if (!isScanning || !html5QrCode) {
    console.log("Scanner is not running.");
    return;
  }

  html5QrCode
    .stop()
    .then(() => {
      isScanning = false;
      html5QrCode = null; // Clear the instance
      startBtn.disabled = false;
      stopBtn.disabled = true;
      resultDiv.textContent = "Camera stopped.";
      resultDiv.style.color = "var(--secondary-color)";
    })
    .catch((err) => {
      console.error(`Failed to stop scanning: ${err}`);
    });
}

// The old stopScanner function is replaced by the new stopScanning function.
// We can rename it for clarity in the navigation logic.
function stopScanner() {
  stopScanning();
}

// --- Message Form Logic (Common to User/Trainer dashboards) ---
function initializeMessageForm() {
  const form = document.getElementById("message-form");
  if (!form) return;

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const content = form.querySelector("textarea").value;
    if (!content) return;

    const submitBtn = form.querySelector('button[type="submit"]');
    submitBtn.disabled = true;
    submitBtn.textContent = "Sending...";

    try {
      await apiCall("/messages", {
        method: "POST",
        body: JSON.stringify({ content }),
      });
      form.querySelector("textarea").value = "";
      loadMessages(); // Reload messages
    } catch (error) {
      showAlert(error.message, "error");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "Send Message";
    }
  });
}

async function loadMessages() {
  try {
    const messages = await apiCall("/messages");
    const list = document.getElementById("message-list");
    if (!list) return;

    list.innerHTML = "";
    messages.forEach((m) => {
      const isSent = m.sender_name !== "Admin User"; // More robust check
      const messageClass = isSent ? "message-sent" : "message-received";
      const senderName = isSent ? "You" : "Admin";
      list.innerHTML += `
                <div class="message ${messageClass}">
                    <strong>${senderName}</strong> (${new Date(
        m.timestamp
      ).toLocaleString()})
                    <p>${m.content}</p>
                </div>`;
    });
    list.scrollTop = list.scrollHeight;
  } catch (error) {
    showAlert(error.message, "error");
  }
}
