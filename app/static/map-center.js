(() => {
  const root = document.querySelector(".mc");
  if (!root) return;
  const one = selector => root.querySelector(selector);
  const tabs = [...root.querySelectorAll("[data-tab]")];
  const empty = one("#mc-empty");
  const mode = one("#mc-mode");
  const sort = one("#mc-sort");
  const metaCount = one("[data-meta-count]");
  const metaFilters = one(".cm-filters-panel");
  if (metaFilters) {
    const wide = window.matchMedia("(min-width: 1200px)");
    metaFilters.open = wide.matches;
    wide.addEventListener("change", () => { metaFilters.open = wide.matches; });
  }
  const updated = Number(root.dataset.updated) * 1000;
  const clock = new Intl.DateTimeFormat("fr-FR", {
    day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZoneName: "short"
  });
  const cards = [...root.querySelectorAll("article[data-start][data-end]")].map(node => {
    const start = Date.parse(node.dataset.start);
    const end = Date.parse(node.dataset.end);
    node.querySelectorAll(".mc-hours time").forEach((field, index) => {
      field.textContent = (index ? "Fin · " : "Début · ") + clock.format(index ? end : start);
    });
    return {node, start, end, timer: node.querySelector("strong"), bar: node.querySelector("progress"),
      name: node.querySelector("h2")?.textContent};
  });
  const enlarge = one(".mc-plan > button");
  if (enlarge) {
    enlarge.hidden = false;
    enlarge.onclick = () => one("dialog").showModal();
  }
  for (const img of root.querySelectorAll(".mc-picture img")) {
    const fallback = () => {
      img.hidden = true;
      img.nextElementSibling.hidden = false;
      if (enlarge) enlarge.hidden = true;
    };
    img.onerror = fallback;
    if (img.complete && !img.naturalWidth) fallback();
  }
  const filters = one(".mc-filters");
  const ageField = one("#mc-age");
  const baseline = Number(root.dataset.now) * 1000;
  const loaded = performance.now();
  let tab = "live";

  function changeText(field, value) {
    if (field.textContent !== value) field.textContent = value;
  }

  function showEmpty(valid, filtered) {
    let title = "Aucune rotation reçue.";
    let help = "Les cartes et leurs horaires apparaîtront ici dès la première mise à jour.";
    if (filtered) {
      title = "Aucune carte pour ce mode";
      help = "Essaie un autre mode ou affiche toutes les cartes de cet onglet.";
    } else if (empty.dataset.error === "1" && !updated) {
      title = "Rotations indisponibles.";
      help = "La dernière mise à jour a échoué. Réessaie plus tard.";
    } else if (tab === "next") {
      title = "Aucune rotation à venir annoncée.";
      help = "Supercell n’a communiqué aucune prochaine carte dans les données reçues. L’heure de fin d’une rotation ne dit pas quelle carte suivra.";
      if (!updated) help = "Aucune donnée reçue pour le moment. Seules les cartes annoncées par Supercell apparaîtront ici.";
    } else if (updated && !valid) {
      title = "Rotations expirées.";
      help = "Les dernières cartes connues ne sont plus actives. Les prochains horaires ne sont pas encore disponibles.";
    } else if (valid) {
      title = "Aucun événement en cours.";
      help = "Consulte l’onglet À venir pour voir les prochaines cartes annoncées.";
    }
    changeText(empty.querySelector("h2"), title);
    changeText(empty.querySelector("p"), help);
    empty.querySelector("button").hidden = !filtered;
  }

  function render() {
    const now = baseline + performance.now() - loaded;
    const stale = now - updated >= Number(root.dataset.ttl) * 1000 || now < updated;
    for (const panel of root.querySelectorAll("[data-meta-live]")) {
      panel.hidden = stale || Date.parse(panel.dataset.metaLive) <= now;
    }
    const reload = one("[data-meta-reload]");
    if (reload) reload.hidden = !stale && cards.every(card => card.end > now);
    if (ageField) {
      const age = Math.floor((now - updated) / 60000);
      ageField.classList.toggle("mc-stale", stale);
      changeText(ageField, stale ? "Données anciennes · " + clock.format(updated)
        : "Mis à jour " + (age ? "il y a " + age + " min" : "à l’instant"));
    }
    const counts = {live: 0, next: 0};
    const available = new Set();
    let visible = 0;
    for (const {node, start, end, timer, bar} of cards) {
      const state = end <= now ? "expired" : start > now ? "next" : "live";
      if (state !== "expired") counts[state]++;
      if (state === tab) available.add(node.dataset.mode);
      if (empty) node.hidden = state !== tab || !!mode.value && mode.value !== node.dataset.mode;
      if (node.hidden) continue;
      visible++;
      node.dataset.state = state;
      bar.hidden = state !== "live";
      if (state === "expired") {
        changeText(timer, "Expiré");
        continue;
      }
      const future = state === "next";
      if (!future) bar.value = (now - start) / (end - start);
      const seconds = Math.ceil(((future ? start : end) - now) / 1000);
      const days = Math.floor(seconds / 86400);
      const time = [Math.floor(seconds / 3600) % 24, Math.floor(seconds / 60) % 60, seconds % 60];
      changeText(timer, (future ? "Début dans " : "Fin dans ") + (days ? days + " j " : "") +
        time.map(n => String(n).padStart(2, "0")).join(":"));
    }
    if (metaCount) changeText(metaCount, String(visible));
    if (!empty) return;
    for (const button of tabs) {
      if (button.dataset.tab !== "rank") changeText(button.querySelector("span"), String(counts[button.dataset.tab]));
    }
    filters.hidden = !counts[tab] || (counts[tab] === 1 && !mode.value);
    for (const option of mode.options) {
      option.hidden = !!option.value && option.value !== mode.value && !available.has(option.value);
    }
    empty.hidden = visible > 0;
    if (!visible && tab !== "rank") showEmpty(counts.live + counts.next, counts[tab] > 0);
  }

  if (empty) {
    one(".mc-tools").hidden = false;
    function selectTab(value) {
      tab = value;
      tabs.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.tab === tab)));
      one("#mc-events").hidden = tab === "rank";
      one("#mc-ranked").hidden = tab !== "rank";
      sort.options[0].text = tab === "next" ? "Heure de début" : "Heure de fin";
      const field = tab === "next" ? "start" : "end";
      cards.sort((a, b) => sort.value === "name" ? a.name.localeCompare(b.name, "fr") : a[field] - b[field]);
      const grid = one(".mc-grid");
      for (const card of cards) grid.append(card.node);
      render();
    }
    tabs.forEach(b => b.onclick = () => {
      mode.value = "";
      selectTab(b.dataset.tab);
    });
    sort.onchange = () => selectTab(tab);
    mode.onchange = render;
    empty.querySelector("button").onclick = () => {
      mode.value = "";
      render();
      mode.focus();
    };
    // Retour depuis la fiche, sans envoyer les filtres au serveur.
    const params = new URLSearchParams(location.hash.slice(1));
    if (params.get("tri") === "name") sort.value = "name";
    mode.value = params.get("mode") || "";
    if (!mode.value) mode.value = "";
    selectTab(params.get("onglet") === "next" ? "next" : "live");
    function remember() {
      const state = new URLSearchParams({onglet: tab, mode: mode.value, tri: sort.value});
      for (const link of root.querySelectorAll(".mc-card")) link.hash = state.toString();
    }
    one(".mc-tools").addEventListener("change", remember);
    one(".mc-tools").addEventListener("click", remember);
    empty.querySelector("button").addEventListener("click", remember);
    remember();
  } else {
    if (location.hash && one(".mc-back")) one(".mc-back").hash = location.hash;
    render();
  }
  setInterval(render, 1000);
  document.addEventListener("visibilitychange", render);
})();
