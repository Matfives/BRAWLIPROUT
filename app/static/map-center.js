(() => {
  const root = document.querySelector(".mc");
  const buttons = root.querySelectorAll("[data-tab]");
  const empty = root.querySelector("#mc-empty");
  const updated = Number(root.dataset.updated) * 1000;
  const clock = new Intl.DateTimeFormat("fr-FR", {
    day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZoneName: "short"
  });
  const cards = [...root.querySelectorAll("article")].map(node => {
    const start = Date.parse(node.dataset.start);
    const end = Date.parse(node.dataset.end);
    const hours = node.querySelector(".mc-hours");
    for (const [label, value] of [["Début", start], ["Fin", end]]) {
      const field = document.createElement("time");
      field.dateTime = new Date(value).toISOString();
      field.textContent = label + " · " + clock.format(value);
      hours.appendChild(field);
    }
    const img = node.querySelector(".mc-picture img");
    if (img) {
      const fallback = () => { img.hidden = true; img.nextElementSibling.hidden = false; };
      img.onerror = fallback;
      if (img.complete && !img.naturalWidth) fallback();
    }
    return {node, start, end, timer: node.querySelector("strong")};
  });
  let tab = "live";
  // Référence serveur, sans dépendre du réglage initial de l’horloge du téléphone.
  const baseline = Number(root.dataset.now) * 1000;
  const loaded = Date.now();
  function render() {
    const now = baseline + Date.now() - loaded;
    if (updated) {
      const age = Math.floor((now - updated) / 60000);
      const stale = now - updated >= Number(root.dataset.ttl) * 1000 || age < 0;
      root.querySelector("#mc-age").textContent = stale
        ? "Données anciennes · " + clock.format(updated)
        : "Mis à jour " + (age ? "il y a " + age + " min" : "à l’instant");
    }
    if (tab === "rank") return;
    let visible = 0;
    let valid = false;
    for (const {node, start, end, timer} of cards) {
      const future = start > now;
      valid ||= end > now;
      node.hidden = end <= now || future !== (tab === "next");
      if (node.hidden) continue;
      visible++;
      const seconds = Math.ceil(((future ? start : end) - now) / 1000);
      const time = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60];
      timer.textContent = (future ? "Début dans " : "Fin dans ") +
        time.map(n => String(n).padStart(2, "0")).join(":");
    }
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
