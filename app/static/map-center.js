(() => {
  const root = document.querySelector(".mc");
  if (!root) return;
  const buttons = root.querySelectorAll("[data-tab]");
  const empty = root.querySelector("#mc-empty");
  const updated = Number(root.dataset.updated) * 1000;
  const clock = new Intl.DateTimeFormat("fr-FR", {
    day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZoneName: "short"
  });
  const cards = [...root.querySelectorAll("article")].map(node => {
    const start = Date.parse(node.dataset.start);
    const end = Date.parse(node.dataset.end);
    node.querySelectorAll(".mc-hours time").forEach((field, index) => {
      field.textContent = (index ? "Fin · " : "Début · ") + clock.format(index ? end : start);
    });
    return {node, start, end, timer: node.querySelector("strong")};
  });
  const detail = !empty;
  const tabs = root.querySelector(".mc-tabs");
  if (tabs) tabs.hidden = false;
  const ageField = root.querySelector("#mc-age");
  for (const img of root.querySelectorAll(".mc-picture img")) {
    if (img) {
      const fallback = () => { img.hidden = true; img.nextElementSibling.hidden = false; };
      img.onerror = fallback;
      if (img.complete && !img.naturalWidth) fallback();
    }
  }
  let tab = "live";
  // Référence serveur, sans dépendre du réglage initial de l’horloge du téléphone.
  const baseline = Number(root.dataset.now) * 1000;
  const loaded = performance.now();
  function render() {
    const now = baseline + performance.now() - loaded;
    if (updated) {
      const age = Math.floor((now - updated) / 60000);
      const stale = now - updated >= Number(root.dataset.ttl) * 1000 || age < 0;
      ageField.textContent = stale
        ? "Données anciennes · " + clock.format(updated)
        : "Mis à jour " + (age ? "il y a " + age + " min" : "à l’instant");
    }
    if (tab === "rank") return;
    let visible = 0;
    let valid = false;
    for (const {node, start, end, timer} of cards) {
      const future = start > now;
      valid ||= end > now;
      const expired = end <= now;
      node.hidden = !detail && (expired || future !== (tab === "next"));
      if (expired && detail) {
        timer.textContent = "Expiré";
        continue;
      }
      if (node.hidden) continue;
      visible++;
      const seconds = Math.ceil(((future ? start : end) - now) / 1000);
      const time = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60];
      const status = future ? "À venir · début dans " : "En cours · fin dans ";
      timer.textContent = status +
        time.map(n => String(n).padStart(2, "0")).join(":");
    }
    if (detail) return;
    empty.hidden = visible > 0;
    if (!visible) {
      const message = !updated ? (empty.dataset.error === "1" ? "Rotations indisponibles." : "Aucune rotation reçue.")
        : !valid ? "Rotations expirées." : tab === "next" ? "Aucune rotation à venir annoncée." : "Aucun événement en cours.";
      if (empty.textContent !== message) empty.textContent = message;
    }
  }
  buttons.forEach(button => button.addEventListener("click", () => {
    tab = button.dataset.tab;
    buttons.forEach(b => b.setAttribute("aria-pressed", String(b === button)));
    root.querySelector("#mc-events").hidden = tab === "rank";
    root.querySelector("#mc-ranked").hidden = tab !== "rank";
    render();
  }));
  render();
  setInterval(render, 1000);
  document.addEventListener("visibilitychange", render);
})();
