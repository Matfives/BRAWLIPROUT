const registration = document.querySelector("[data-registration]");

if (registration) {
  const code = document.querySelector("#registration-code");
  if (code) {
    const cells = code.parentElement.querySelector(".registration-otp-cells");
    const updateCells = () => {
      Array.from(cells.children).forEach((cell, index) => {
        cell.textContent = code.value[index] ?? "";
      });
    };
    cells.hidden = false;
    code.parentElement.classList.add("registration-otp-enhanced");
    code.addEventListener("input", updateCells);
    code.form.addEventListener("reset", () => queueMicrotask(updateCells));
    updateCells();
  }

  const password = document.querySelector("#registration-password");
  if (password) {
    const toggle = registration.querySelector(".registration-password-toggle");
    const passwords = toggle.getAttribute("aria-controls").split(/\s+/).map(id => document.getElementById(id));
    const meter = document.querySelector("#registration-strength");
    const strengthText = document.querySelector("#registration-strength-text");
    const strengths = ["En attente du mot de passe", "Trop court", "Faible", "Moyenne", "Forte"];
    const updateStrength = () => {
      const length = password.value.length;
      const distinct = new Set(password.value).size;
      let strength = 0;
      if (length && length < password.minLength) strength = 1;
      else if (length && distinct < 6) strength = 2;
      else if (length >= 18 && distinct >= 10) strength = 4;
      else if (length) strength = 3;
      meter.value = strength;
      strengthText.textContent = strengths[strength];
    };
    toggle.hidden = false;
    meter.parentElement.hidden = false;
    toggle.addEventListener("click", () => {
      const showing = password.type === "password";
      for (const input of passwords) input.type = showing ? "text" : "password";
      toggle.textContent = showing ? "Masquer" : "Afficher";
      toggle.setAttribute("aria-label", showing ? "Masquer les mots de passe" : "Afficher les mots de passe");
    });
    toggle.setAttribute("aria-label", "Afficher les mots de passe");
    password.addEventListener("input", updateStrength);
    password.form.addEventListener("reset", () => queueMicrotask(updateStrength));
    updateStrength();
  }

  const send = registration.querySelector("[data-send-code]");
  const create = registration.querySelector("[data-create-account]");
  const codeStatus = document.querySelector("#registration-code-status");
  const remaining = document.querySelector("#registration-remaining");
  const delay = document.querySelector("#registration-delay");
  const wait = document.querySelector("#registration-wait");
  const sendAvailable = send && !send.disabled;
  const canConfirm = codeStatus?.dataset.codeAvailable === "true";
  const loadedAt = performance.now();
  const serverNow = Number(registration.dataset.serverNow);
  const expiresAt = Number(registration.dataset.expiresAt);
  const resendAt = Number(registration.dataset.resendAt);
  const formatTime = seconds => [Math.floor(seconds / 60), seconds % 60]
    .map(value => String(value).padStart(2, "0")).join(":");

  const updateTimers = () => {
    const now = serverNow + (performance.now() - loadedAt) / 1000;
    const untilResend = Math.max(0, Math.ceil(resendAt - now));
    const untilExpiry = Math.max(0, Math.ceil(expiresAt - now));
    if (send) send.disabled = !sendAvailable || untilResend > 0 || send.form.getAttribute("aria-busy") === "true";
    if (delay) {
      delay.hidden = untilResend === 0;
      wait.textContent = formatTime(untilResend);
    }
    if (create) create.disabled = !canConfirm || !untilExpiry || create.form.getAttribute("aria-busy") === "true";
    if (remaining && untilExpiry) {
      remaining.textContent = formatTime(untilExpiry);
    } else if (remaining && !remaining.parentElement.hidden) {
      remaining.parentElement.hidden = true;
      const expiryStatus = codeStatus.querySelector('[role="status"]');
      expiryStatus.hidden = false;
      expiryStatus.textContent = "Code expiré. Demande un nouveau code.";
    }
  };
  updateTimers();
  if (send || remaining) setInterval(updateTimers, 250);

  const loadingForms = registration.querySelectorAll("form[data-busy-label]");
  for (const form of loadingForms) {
    const button = form.querySelector("button[type=submit]");
    const label = button.textContent;
    const initiallyDisabled = button.disabled;
    form.addEventListener("submit", event => {
      if (form.getAttribute("aria-busy") === "true") {
        event.preventDefault();
        return;
      }
      form.setAttribute("aria-busy", "true");
      button.textContent = form.dataset.busyLabel;
      button.disabled = true;
    });
    window.addEventListener("pagehide", () => form.reset());
    window.addEventListener("pageshow", event => {
      if (!event.persisted) return;
      form.reset();
      form.removeAttribute("aria-busy");
      button.textContent = label;
      button.disabled = initiallyDisabled;
      updateTimers();
    });
  }
}
