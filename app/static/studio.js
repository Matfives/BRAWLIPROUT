(() => {
  const base = location.pathname;
  const form = document.querySelector("#studio-config");
  const controls = form.elements;
  const models = JSON.parse(form.dataset.models);
  const saved = JSON.parse(form.dataset.config);
  const profile = JSON.parse(document.querySelector("#stream-overlay").dataset.profile);
  const fields = document.querySelector("#stream-fields .studio-choices");
  const feedback = document.querySelector("#studio-feedback");
  const secret = document.querySelector("#secret-link");
  const url = secret.querySelector("input");
  const apply = document.querySelector("#apply-overlay");
  const issue = document.querySelector("#issue-link");
  const revoke = document.querySelector("#revoke-link");
  let active = !revoke.disabled;
  let saving = false;
  let latest, generation = "", skew = 0, running = false;
  function snapshot() {
    if (!latest || latest.player_tag !== profile.tag) return profile;
    const mode = controls.model.value === "goal" ? "mixed" : controls.model.value;
    return {...latest.state.values,...latest.state[mode]};
  }
  const selections = {mixed:["player","trophies","rank","elo","wins"]};
  const accents = {trophies:"#ffca48",ranked:"#bf8aff",mixed:"#6ae6e1",goal:"#ffca48"};
  for (const [key,value] of Object.entries(saved)) {
    if (key !== "fields") controls.namedItem(key).value = value ?? "";
  }
  if (saved.model) selections[saved.model] = saved.fields;
  function choices() {
    const model = controls.model.value;
    fields.replaceChildren();
    document.querySelector("#stream-fields").hidden = model === "goal";
    for (const key of models[model]) {
      const box = document.createElement("input");
      box.type = "checkbox";
      box.value = key;
      box.checked = (selections[model] || models[model]).includes(key);
      const label = document.createElement("label");
      label.append(box,streamOverlay.labels[key]);
      fields.append(label);
    }
  }
  function configuration() {
    const config = Object.fromEntries(new FormData(form));
    for (const node of form.querySelectorAll("input[type=range],input[type=number]")) {
      config[node.name] = node.value === "" ? null : Number(node.value);
      if (node.type==="range") {
        const output = node.parentElement.querySelector("output");
        output.value = node.value+output.dataset.unit;
      }
    }
    config.fields = Array.from(fields.querySelectorAll(":checked"),box=>box.value);
    return config;
  }
  function preview() {
    document.querySelector('#stream-goal').disabled = false;
    const config = configuration();
    selections[config.model] = config.fields;
    const goal = config.fields.includes("goal");
    document.querySelector("#stream-goal").hidden = !goal;
    document.querySelector("#stream-goal").disabled = !goal;
    for (const box of fields.querySelectorAll("input")) {
      box.disabled = !box.checked && config.model==="mixed" && config.fields.length>=6;
    }
    streamOverlay.render(config,snapshot());
    return config;
  }
  choices();
  preview();
  form.addEventListener("input",e=>{
    if (e.target.name==="model") {
      controls.color.value = accents[controls.model.value];
      choices();
    }
    preview();
    feedback.textContent = "Aperçu local · Modifications à appliquer";
  });
  form.addEventListener("submit",e=>e.preventDefault());
  async function save(action) {
    if (saving) return;
    const config = preview();
    const command = !["apply","issue","revoke"].includes(action);
    if (action==="reset" && !confirm("Clôturer et archiver le live, puis en démarrer un nouveau avec ces réglages ?")) return;
    if (["start","reset","apply","issue"].includes(action)) {
      if (!profile.tag) {
        feedback.textContent = "Choisis d’abord un joueur.";
        return;
      }
      if (!config.fields.length) {
        feedback.textContent = "Sélectionne au moins un indicateur.";
        return;
      }
      if (!form.reportValidity() || (config.fields.includes("goal") && config.target<=config.start)) {
        feedback.textContent = "La cible doit dépasser le départ.";
        return;
      }
    }
    if (active && !command && action!=="apply" && !confirm("L’URL OBS actuelle cessera de fonctionner. Continuer ?")) return;
    const body = new URLSearchParams({action,tag:profile.tag,config:JSON.stringify(config),csrf_token:form.dataset.csrf});
    body.set("generation",generation);
    if (action==="reset") body.set("confirm","yes");
    saving = true;
    buttons();
    apply.disabled = issue.disabled = revoke.disabled = true;
    try {
      const response = await fetch(base,{method:"POST",body,redirect:"error"});
      if (!response.ok) {
        const problem = await response.json();
        feedback.textContent = typeof problem.detail==="string" ? problem.detail : "Action refusée.";
        return;
      }
      const result = await response.json();
      if (command) {
        feedback.textContent = action==="refresh" ? "Demande traitée · Vérifie le dernier succès." : "Session mise à jour.";
        await sync(true);
        return;
      }
      if (action!=="apply") {
        active = Boolean(result.token);
        url.value = active ? location.origin+"/overlay#"+result.token : "";
        secret.hidden = !active;
        issue.textContent = (active ? "Régénérer" : "Créer")+" l’URL OBS";
      }
      feedback.textContent = action==="revoke" ? "URL révoquée." : "Réglages enregistrés · "+(active ? "URL active" : "URL inactive");
    } catch {
      feedback.textContent = "Enregistrement non confirmé. Vérifie ta connexion et recharge le Studio.";
    } finally {
      saving = apply.disabled = issue.disabled = false;
      revoke.disabled = !active;
      buttons();
    }
  }
  apply.onclick = ()=>save("apply");
  issue.onclick = ()=>save("issue");
  revoke.onclick = ()=>save("revoke");
  document.querySelector("#copy-link").onclick = async()=>{
    try {
      await navigator.clipboard.writeText(url.value);
      feedback.textContent = "URL copiée. Garde-la privée.";
    } catch { url.select(); }
  };
  window.addEventListener("pagehide",()=>{url.value="";secret.hidden=true;});
  for (const button of document.querySelectorAll("[data-add]")) {
    button.onclick = ()=>{
      const value = snapshot().trophies;
      if (!Number.isFinite(value)) {
        feedback.textContent = "Trophées indisponibles.";
        return;
      }
      controls.metric.value = "trophies";
      controls.start.value = value;
      controls.target.value = value + Number(button.dataset.add);
      controls.target.dispatchEvent(new Event("input",{bubbles:true}));
    };
  }
  let demo = 0;
  for (const [label,kind] of [["Victoire","win"],["Défaite","loss"],["+12 trophées","win"],
    ["−8 trophées","loss"],["+35 ELO","win"],["−21 ELO","loss"],["Série ×5","streak"],
    ["Palier 75 %","milestone"],["Objectif atteint !","celebrate"]]) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.onclick = ()=>{
      streamOverlay.event("demo-"+(++demo),label,kind,true);
      document.querySelector("#demo-status").textContent = "Démo · "+label;
    };
    document.querySelector("#demo-events").append(button);
  }

const get = id=>document.getElementById(id);
  const number = n=>Number.isFinite(n) ? n.toLocaleString("fr-FR") : "—";
  const date = t=>t ? new Date(t*1000).toLocaleString("fr-FR") : "—";
  const duration = s=>new Date(Math.max(0,s)*1000).toISOString().slice(11,19);
  const reasons = {stop:"Terminée",expired:"Expirée",reset:"Réinitialisée",interrupted:"Interrompue",
    restored:"Restaurée",revoked:"Droits retirés"};
  const commands = document.querySelectorAll("[data-command]");
  for (const button of commands) button.onclick = ()=>save(button.dataset.command);
  function buttons() {
    for (const button of commands) {
      const action = button.dataset.command;
      button.disabled = saving || (action==="start" ? running : !running) ||
        (action==="extend" && latest.expires_at-latest.started_at>=28800);
    }
    if (get("stream-tag")) {
      get("stream-tag").disabled = running;
      get("stream-tag").form.querySelector("button").disabled = running;
    }
  }
  function create(tag,text,cls="") {
    const node = document.createElement(tag);
    node.textContent = text;
    node.className = cls;
    return node;
  }
  function tile(label,value) {
    const node = create("div","","live-tile");
    node.append(create("small",label),create("strong",value));
    return node;
  }
  function report(row) {
    const state = row.state, values = state.values || {}, initial = state.initial || {};
    const content = create("div","","live-report");
    const score = state.mixed || {};
    const rate = stats=>stats.rate==null ? "—" : number(stats.rate)+" %";
    const delta = v=>v>0 ? "+"+number(v) : number(v);
    const grid = create("div","","live-grid");
    grid.append(tile("Δ Trophées",delta(values.gain)),tile("Δ ELO",delta(values.eloGain)),
      tile("Parties",number(score.games)),tile("V / D",number(score.wins)+" / "+number(score.losses)),
      tile("Winrate",rate(score)),tile("Δ Prestige",delta(values.prestigeGain)));
    content.append(grid);
    for (const [mode,title,key] of [["trophies","Trophées","trophies"],["ranked","Classé","elo"]]) {
      const stats = state[mode] || {};
      const ranks = mode==="ranked" ? " · "+(initial.rank||"—")+" → "+(values.rank||"—")+" · ELO" : "";
      content.append(create("h3",title+ranks+" "+number(initial[key])+" → "+number(values[key])),
        create("p",number(stats.games)+" parties · "+number(stats.wins)+" V / "+number(stats.losses)+" D · "+
          rate(stats)+" · Égalités "+number(stats.draws)+" · Inconnus "+number(stats.unknown)+
          " · Série "+number(stats.streak)+" · Record "+number(stats.best)));
    }
    const notes = [];
    if (!state.success) notes.push("Aucune collecte complète");
    if (state.partial) notes.push("Relevés incomplets");
    if (state.gap) notes.push("Journal limité à 25 parties, lacunes possibles");
    if (state.late) notes.push("Références tardives · "+state.late.map(k=>streamOverlay.labels[k]).join(", "));
    if (state.seasonChange) notes.push("Changement de saison · variation ELO indisponible");
    content.append(create("p",notes.join(" · ") || "Aucune lacune détectée","live-note"));
    return content;
  }
  const older = get("older-lives");
  let cursor;
  older.onclick = async()=>{
    const before = cursor;
    older.disabled = true;
    try {
      const params = new URLSearchParams({history:true,before,tag:profile.tag || ""});
      const response = await fetch(base+"/sessions?"+params,{redirect:"error",cache:"no-store"});
      if (!response.ok) throw Error();
      const page = await response.json();
      if (cursor===before) archive(page,true);
    } catch {
      get("history-status").textContent = "Historique indisponible. Réessaie dans un instant.";
    } finally { older.disabled = false; }
  };
  function archive({rows,before}, append=false) {
    const list = get("live-list");
    if (!append) list.replaceChildren();
    cursor = before;
    older.hidden = !cursor;
    get("history-status").textContent = append ? rows.length+" sessions chargées." : "";
    for (const row of rows.filter(r=>r.reason)) {
      const item = create("details","");
      item.append(create("summary",date(row.started_at)+" · "+row.player_tag+" · "+
        duration(row.ended_at-row.started_at)+" · "+reasons[row.reason]),report(row));
      list.append(item);
    }
    if (!list.children.length) list.append(create("p","Aucune session terminée."));
  }
  let info, version = "", requestId = 0;
  function clock() {
    if (!running) return;
    const now = Math.floor(Date.now()/1000+skew);
    get("live-timing").replaceChildren(tile("Début",date(latest.started_at)),
      tile("Écoulé",duration(now-latest.started_at)),tile("Restant",duration(latest.expires_at-now)),
      tile("Dernier succès",date(latest.state.success)),tile("Prochaine collecte",info.due>=latest.expires_at ? "—" : date(info.due)));
  }
  async function sync(history=false) {
    const id = ++requestId;
    try {
      const params = new URLSearchParams({history,tag:profile.tag || ""});
      const response = await fetch(base+"/sessions?"+params,{redirect:"error",cache:"no-store"});
      if (response.status===403 || response.status===409) {
        location.replace("/streaming");
        return;
      }
      if (!response.ok) throw Error();
      const data = await response.json();
      if (id!==requestId) return;
      info = data;
      if (data.quota) {
        const q = data.quota;
        get("live-quota").replaceChildren(
          tile("Compte · 24 h",duration(q.used.account)),
          tile("Joueur · 24 h",duration(q.used.tag)),
          tile("Disponible / "+q.limit/3600+" h",duration(q.remaining)),
          tile("Durée maximale",duration(Math.min(q.remaining,28800))));
        if (data.rows[0] && !data.rows[0].reason) {
          const left = Math.min(q.remaining,28800 - (data.now-data.rows[0].started_at));
          get("live-quota").lastElementChild.replaceWith(tile("Encore possible",duration(left)));
        }
        const places = data.capacity ? "Places disponibles · "+data.available+" / "+data.capacity+" · " : "";
        get("quota-note").textContent = places+"Relevé toutes les "+data.interval+" s · "+
          (q.release ? "Temps récupéré progressivement dès le "+date(q.release) : "Quota intact")+
          " · Le plus petit solde entre compte et joueur limite la durée du live.";
      }
      skew = data.now-Date.now()/1000;
      const last = data.rows[0];
      if (!history && (last?.id!==latest?.id || last?.reason!==latest?.reason)) return sync(true);
      latest = last;
      running = Boolean(latest && !latest.reason);
      generation = latest?.state.generation || "";
      if (history) archive(data);
      get("live-state").textContent = running ? "● En direct · "+latest.player_tag : "Inactive";
      get("live-panel").classList.toggle("running",running);
      get("live-error").textContent = running ? [data.pause ? "API suspendue · "+data.pause+" s" : "",
        data.error,latest.state.error].filter(Boolean).join(" · ") : "";
      if (!running) get("live-timing").replaceChildren();
      clock();
      buttons();
      const next = JSON.stringify(latest);
      if (version!==next) {
        version = next;
        if (running && latest.player_tag!==profile.tag) {
          location.replace(base);
          return;
        }
        if (latest?.player_tag===profile.tag && latest.state.values) {
          const values = latest.state.values;
          for (const node of document.querySelectorAll("[data-live]")) {
            const value=values[node.dataset.live];
            node.textContent = typeof value==="string" ? value : number(value);
          }
          if (values.name) document.querySelector(".studio-player h2").textContent=values.name;
          if (values.avatar) {
            const icon = document.querySelector(".studio-player .game-icon");
            if (icon && !icon.querySelector("img")) {
              const image = new Image(68,68);
              image.referrerPolicy="no-referrer";
              image.alt="";
              icon.append(image);
            }
            const image = icon?.querySelector("img");
            if (image && image.src!==values.avatar) image.src=values.avatar;
          }
          get("live-observed").textContent = (running ? "Live · " : "Bilan · ")+date(latest.state.profileAt);
          if (latest.state.profileAt) get("cache-hint")?.remove();
        }
        get("live-stats").replaceChildren();
        if (running) get("live-stats").append(report(latest));
        preview();
      }
    } catch {
      get("live-error").textContent = "Synchronisation interrompue. Nouvelle tentative automatique.";
    }
  }
  sync(true);
  setInterval(clock,1000);
  setInterval(()=>sync(),5000);
})();
