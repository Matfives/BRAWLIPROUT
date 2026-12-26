// Rendu commun à la source OBS et à l’aperçu administrateur.
window.streamOverlay = (() => {
  const root = document.querySelector("#stream-overlay");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const labels = {
    player:"Joueur", trophies:"Trophées", gain:"Gain de trophées", wins:"Victoires",
    losses:"Défaites", rate:"Taux de victoire", games:"Parties", streak:"Série",
    prestige:"Prestige", prestigeGain:"Gain de prestige", rank:"Rang", elo:"ELO",
    eloGain:"Gain d’ELO", goal:"Objectif"
  };
  const number = value => Number.isFinite(value) ? value.toLocaleString("fr-FR") : "—";
  const previous = new Map();
  const played = new Set();
  let current;
  function element(tag, style, text) {
    const node = document.createElement(tag);
    node.className = style;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function count(node, from, to) {
    node.textContent = number(to);
    if (!Number.isFinite(from) || from === to || !Number.isFinite(to) || !animated()) return;
    const start = performance.now();
    function step(now) {
      if (!node.isConnected) return;
      const t = Math.min(1, (now-start)/440);
      node.textContent = number(Math.round(from + (to-from)*(1-(1-t)**3)));
      if (t < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }
  const animated = () => current.motion !== "off" && !reduced.matches;
  function identity(key, profile) {
    const rank = key === "rank";
    const text = (rank ? profile.rank : profile.name) || "—";
    const src = rank ? profile.emblem : profile.avatar;
    const item = element("div","ov-identity");
    const badge = element("span","ov-icon",text.slice(0,1));
    if (src) {
      const image = new Image(60,60);
      image.alt = "";
      image.referrerPolicy = "no-referrer";
      image.onerror = () => image.remove();
      image.onload = () => badge.replaceChildren(image);
      image.src = src;
    }
    const content = element("div","ov-text");
    content.append(element("small","",labels[key]),element("strong","",text));
    item.append(badge,content);
    return item;
  }
  function goal(config, value) {
    const {start,target,metric,caption,bar} = config;
    const block = element("div","ov-goal");
    const heading = element("div","ov-line");
    heading.append(element("strong","",caption.trim() || "Objectif · "+labels[metric]));
    block.append(heading);
    if (![start,target].every(Number.isSafeInteger) || start<0 || target<=start) {
      block.append(element("small","","Choisis une cible supérieure au départ"));
      return block;
    }
    const valid = Number.isFinite(value);
    const percent = valid ? (value-start)*100/(target-start) : null;
    const reached = valid && value>=target;
    const color = reached ? "#ffd258" : percent>=75 ? "#60ed99" : percent>=50 ? "#ffdf42" :
      percent>=25 ? "#ff963d" : "#ff535e";
    const status = valid ? number(Math.floor((value-start)*1000/(target-start))/10)+" %" : "—";
    heading.append(element("b","",status));
    const track = element("div","ov-track");
    const fill = element("div","ov-fill "+bar);
    fill.style.setProperty("--progress",color);
    fill.style.width = Math.max(0,Math.min(100,percent ?? 0))+"%";
    track.append(fill);
    const legend = element("div","ov-line");
    legend.append(element("span","",labels[metric]+" · "+number(value)+" / "+number(target)),
      element("b","",reached ? "Objectif atteint !" : valid ? "Reste "+number(target-value) : "Indisponible"));
    block.append(track,legend,element("small","","Départ "+number(start)));
    return block;
  }
  function render(config, profile) {
    const oldBar = root.querySelector(".ov-fill");
    const oldWidth = oldBar?.style.width;
    const oldColor = oldBar?.style.getPropertyValue("--progress");
    const sameMetric = current?.metric === config.metric;
    current = config;
    root.dataset.layout = config.layout;
    root.dataset.motion = config.motion;
    root.dataset.model = config.model;
    for (const key of ["font","border","radius","gap"]) root.style.setProperty("--"+key,config[key]+"px");
    root.style.setProperty("--accent",config.color);
    root.style.setProperty("--end",config.endColor);
    root.style.setProperty("--alpha",config.opacity/100);
    root.style.setProperty("--align",config.align);
    const group = element("div","ov-group");
    for (const key of config.fields) {
      if (key === "player" || key === "rank") group.append(identity(key,profile));
      else if (key === "goal") group.append(goal(config,profile[config.metric]));
      else {
        const item = element("div","ov-stat "+key);
        const value = element("strong","");
        count(value,previous.get(key),profile[key]);
        if (key === "rate" && Number.isFinite(profile[key])) item.classList.add("percent");
        previous.set(key,profile[key]);
        item.append(element("small","",labels[key]),value);
        group.append(item);
      }
    }
    const brand = element("div","ov-brand",root.dataset.signature);
    root.replaceChildren(group,brand);
    const fill = root.querySelector(".ov-fill");
    if (animated() && fill && oldBar && sameMetric) {
      const width = fill.style.width;
      const color = fill.style.getPropertyValue("--progress");
      fill.style.width = oldWidth;
      fill.style.setProperty("--progress",oldColor);
      void fill.offsetWidth;
      fill.style.width = width;
      fill.style.setProperty("--progress",color);
    }
    fit();
  }
  function fit() {
    if (!current) return;
    const frame = document.querySelector("#stream-frame");
    const width = root.offsetWidth, height = root.offsetHeight;
    const scale = current.size/100;
    const available = frame ? frame.parentElement.clientWidth-24 : innerWidth;
    const ratio = Math.min(scale,available/width,(frame ? 520 : innerHeight)/height);
    root.style.transform = "scale("+ratio+")";
    if (frame) {
      frame.style.width = width*ratio+"px";
      frame.style.height = height*ratio+"px";
      document.querySelector("#dimensions").textContent = Math.ceil(width*scale)+" × "+Math.ceil(height*scale)+" px";
    }
  }
  addEventListener("resize",fit);
  new ResizeObserver(fit).observe(root);

  function event(id, text, kind, demo=false) {
    if (played.has(id)) return;
    played.add(id);
    if (played.size>512) played.delete(played.values().next().value);
    root.querySelector(".ov-event")?.remove();
    const card = element("div","ov-event "+kind);
    card.append(element("small","",demo ? "DÉMO" : root.dataset.signature),element("strong","",text));
    const delta = /^([+−])(\d+) (.+)$/.exec(text);
    if (demo && delta && animated()) {
      const counter = element("span","");
      card.lastChild.replaceChildren(delta[1],counter," "+delta[3]);
      count(counter,0,Number(delta[2]));
    }
    if (kind==="celebrate" && animated() && current.motion==="dynamic") {
      for (let i=0;i<30;i++) {
        const particle = element("i","");
        particle.style.left = (i*37%100)+"%";
        particle.style.animationDelay = (i%7)*50+"ms";
        card.append(particle);
      }
    }
    root.append(card);
    setTimeout(()=>card.remove(),2100);
  }
  if (document.body.classList.contains("obs-source")) {
    const token = location.hash.slice(1);
    let last = "", generation, cursor = 0, timer;
    const queue = [];
    function play() {
      if (!queue.length) return;
      const next = queue.shift();
      event(generation+"-"+next.id,next.text,next.kind);
      timer = setTimeout(()=>{timer=null; play();},2250);
    }
    function consume(state) {
      // La première lecture positionne le curseur, y compris après un rechargement OBS.
      for (let i=queue.length-1;i>=0;i--) {
        if (queue[i].mode!==state.config.model || !state.config.fields.includes(queue[i].field)) queue.splice(i,1);
      }
      if (state.generation !== generation) {
        clearTimeout(timer);
        timer = null;
        queue.length = 0;
        generation = state.generation;
      } else if (generation && state.seq > cursor) {
        queue.push(...state.events.filter(e=>e.id>cursor));
        queue.splice(0,Math.max(0,queue.length-4));
        if (!timer) play();
      }
      cursor = state.seq || 0;
    }
    async function sync() {
      const timeout = new AbortController();
      const abortTimer = setTimeout(()=>timeout.abort(),8000);
      try {
        const response = await fetch("/overlay/state",{credentials:"omit",cache:"no-store",redirect:"error",
          signal:timeout.signal,headers:{Authorization:"Bearer "+token}});
        if ([401,403,404].includes(response.status)) {
          clearTimeout(timer);
          queue.length = 0;
          root.replaceChildren();
          root.hidden = true;
          return;
        }
        if (response.ok) {
          const state = await response.json();
          const key = JSON.stringify(state);
          if (key!==last && state.config && state.profile) {
            root.hidden = false;
            if (generation!==state.generation) previous.clear();
            render(state.config,state.profile);
            consume(state);
            last = key;
          }
        }
      } catch { /* Conserver le dernier rendu valide si la connexion est interrompue. */ }
      finally { clearTimeout(abortTimer); }
      setTimeout(sync,5000);
    }
    root.hidden = true;
    if (/^[A-Za-z0-9_-]{43}$/.test(token)) sync();
  }
  return {render,event,labels};
})();
