(() => {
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
    streamOverlay.render(config,profile);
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
    if (action!=="revoke") {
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
    if (active && action!=="apply" && !confirm("L’URL OBS actuelle cessera de fonctionner. Continuer ?")) return;
    const body = new URLSearchParams({action,tag:profile.tag,config:JSON.stringify(config),csrf_token:form.dataset.csrf});
    saving = true;
    apply.disabled = issue.disabled = revoke.disabled = true;
    try {
      const response = await fetch("/admin/streaming",{method:"POST",body,redirect:"error"});
      if (!response.ok) throw Error();
      const result = await response.json();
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
})();
