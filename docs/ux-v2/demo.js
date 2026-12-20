"use strict";

const $ = selector => document.querySelector(selector);
const all = selector => [...document.querySelectorAll(selector)];
const icon = name => `<svg class="icon" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const number = n => n.toLocaleString("fr-FR", {maximumFractionDigits: 1});
const date = daysAgo => new Date(2026, 11, 13 - daysAgo).toLocaleDateString("fr-FR", {day:"numeric", month:"short"});
const portrait = id => `../../app/static/brawler-portraits/${16000000 + id}.webp`;

// Jeu de données local. La définition de chaque écart figure dans le détail de la carte.
const players = [
  {name:"Nova", tag:"#2PG8QY", avatar:"assets/28000014.png", total:48256, elo:9340,
    prestige:3420, gains:[124, -35, 162, 85, 72, 76], last:[110, 61.2, 3380],
    modes:[[18,25],[12,20],[16,20],[10,21],[18,30]], draws:4, unknown:8},
  {name:"Pixel", tag:"#8VQ02P", avatar:portrait(5), total:36514, elo:9220,
    prestige:2180, gains:[95, 4, 20, -35, 65, 81], last:[115, 64.8, 2155],
    modes:[[12,20],[18,22],[10,20],[14,20],[13,24]], draws:2, unknown:4}
];
const roster = [
  ["Mortis",11,30,210], ["Colt",1,25,156], ["Spike",5,20,98],
  ["Shelly",0,18,55], ["Corbac",12,17,-15], ["Léon",23,18,-20]
];
const names = ["Brawl Ball", "Prime", "Braquage", "Hors-jeu", "Razzia"];
const counts = ["Victoires","Défaites","Égalités","Résultats inconnus"];
const dialog = $("dialog");
const cursor = $("#cursor");
let player = players[0];
let games, wins, decisive, rate, picks, stats;
let days = 30;
let mode = 0;
let frame;

function calculate() {
  decisive = player.modes.reduce((sum, pair) => sum + pair[1], 0);
  wins = player.modes.reduce((sum, pair) => sum + pair[0], 0);
  games = decisive + player.draws + player.unknown;
  rate = Math.round(1000 * wins / decisive) / 10;
  const gain = player.gains.reduce((sum, n) => sum + n, 0);
  picks = player === players[0] ? roster : roster.map(([name,id],i) =>
    [name, id, [27,23,19,17,14,12][i], [120,86,54,10,-10,-30][i]]);
  stats = [
    ["cup","Trophées",player.total,gain,"Écart entre le premier et le dernier relevé de la semaine."],
    ["battle","Parties",games,games-player.last[0],"Parties archivées cette semaine, tous résultats confondus. Variation par rapport à la semaine précédente."],
    ["target","Taux de victoire",rate,+(rate-player.last[1]).toFixed(1),`${wins} victoires sur ${decisive} résultats décisifs. Évolution en points par rapport à la semaine précédente.`],
    ["star","Prestige",player.prestige,player.prestige-player.last[2],"Trophées de prestige du compte. Variation entre les relevés de début et de fin de semaine."]
  ];
}

const signed = n => (n > 0 ? "+" : "") + number(n);
const delta = (n,unit="") => `<span class="delta${n < 0 ? " loss" : ""}">${icon("trend")}${signed(n)}${unit}</span>`;
const display = (i,n) => number(n) + (i === 2 ? " %" : "");
// Miniatures illustratives. Seule la courbe principale porte des relevés datés.
function spark(i) {
  const values = [
    [18,25,23,37,29,39,45,43,59,48,55,72,65,84],
    [26,19,42,38,65,32,28,52,48,78,58,66,74,89],
    [18,34,25,46,38,50,59,56,73,53,56,68,64,87],
    [18,28,22,44,46,38,64,53,60,74,68,80,74,92]
  ][i];
  if (stats[i][3] < 0) values.reverse();
  const points = values.map((n,j) => `${2+7.3*j},${100-n}`).join(" ");
  return `<svg class="spark" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
    <defs><linearGradient id="spark${i}" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".25"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs>
    <polygon points="2,100 ${points} 97,100" fill="url(#spark${i})"/>
    <polyline points="${points}" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`;
}

function metrics() {
  $(".metrics").innerHTML = stats.map(([symbol,label,n,d],i) =>
    `<button class="metric panel" data-open="stat-${i}" aria-label="${label} · ${display(i,n)} · ${signed(d)}${i===2?" points":""} · Détails">
      <span class="label"><i>${icon(symbol)}</i>${label}</span>
      <strong>${display(i,n)}</strong>${delta(d,i===2?" pts":"")}${spark(i)}
    </button>`).join("");
  cancelAnimationFrame(frame);
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const start = performance.now();
  const fields = all(".metric strong");
  function tick(now) {
    const t = Math.min(1, Math.max(0, (now-start)/570));
    fields.forEach((field,i) => {
      const n = stats[i][2] * (1-(1-t)**3);
      field.textContent = display(i,i===2 ? n : Math.round(n));
    });
    if (t < 1) frame = requestAnimationFrame(tick);
  }
  frame = requestAnimationFrame(tick);
}

// Un relevé par jour, les six derniers écarts correspondent au bilan du lundi au dimanche.
function historySeries() {
  const changes = [84,92,-35,32,136,-45,72,50,198,-12,32,37,-68,105,64,12,120,-32,185,69,-55,74,52];
  const series = [player.total];
  for (let i=0; i<days-1; i++) {
    const gain = i<6 ? player.gains[5-i] : changes[(89-i)%changes.length];
    series.unshift(series[0]-gain);
  }
  return series;
}

let points, left, span;
function chart() {
  const values = historySeries();
  const svg = $("#curve");
  const w = svg.clientWidth, h = svg.clientHeight;
  const max = Math.max(...values), min = Math.min(...values);
  const step = Math.ceil((max-min)/4/50)*50;
  const base = Math.floor(min/step)*step;
  const rows = Math.ceil((max-base)/step);
  left = 51;
  span = w-left-19;
  const floor = h-29;
  const y = n => floor - (n-base)/(rows*step)*(floor-12);
  points = values.map((v,i)=>[left+i*span/(days-1),y(v),v,date(days-i-1)]);
  const line = points.map(([x,y])=>x+","+y).join(" ");
  const labels = w<420 ? 3 : days===7 ? 6 : 5;
  let grid = "";
  for (let i=0; i<=rows; i++) {
    const value = base+i*step;
    grid += `<text x="0" y="${y(value)+4}">${number(value)}</text>
      <path d="M${left} ${y(value)}h${span}" stroke="#373b45" stroke-dasharray="4 4"/>`;
  }
  for (let i=0; i<=labels; i++) {
    const [x,,,label] = points[Math.round(i*(days-1)/labels)];
    grid += `<text x="${Math.min(x,w-24)}" y="${h-4}" text-anchor="middle">${label}</text>`;
  }
  svg.innerHTML = `<defs><linearGradient id="fade" x2="0" y2="1"><stop stop-color="#ffcd53" stop-opacity=".34"/>
      <stop offset="1" stop-color="#ffcd53" stop-opacity=".01"/></linearGradient></defs>
    ${grid}<polygon points="${left},${floor} ${line} ${left+span},${floor}" fill="url(#fade)"/>
    <polyline points="${line}" stroke="#ffcd53" stroke-width="3" stroke-linejoin="round" fill="none"/>
    <g id="mark"><path d="M0 5V${floor}" stroke="#ffcd53" stroke-dasharray="4 4"/>
    <circle r="6" stroke="#181b22" stroke-width="3" fill="#ffcd53"/></g>`;
  $(".gain").innerHTML = `<strong>${signed(player.total-values[0])}</strong> sur ${days} jours`;
  cursor.max = days-1;
  selectPoint(+cursor.value);
}

function selectPoint(index) {
  const [x,y,n,label] = points[index];
  cursor.value = index;
  cursor.setAttribute("aria-valuetext", `${label} · ${number(n)} trophées`);
  $("#mark").setAttribute("transform",`translate(${x} 0)`);
  $("#mark circle").setAttribute("cy",y);
  const tip = $(".tip");
  tip.innerHTML = `${label}<strong>${number(n)}</strong>`;
  tip.style.left = (x > left+tip.offsetWidth+12 ? x-tip.offsetWidth-12 : x+12)+"px";
  tip.style.top = (y >= tip.offsetHeight+12 ? y-tip.offsetHeight-12 : y+12)+"px";
}

function pointAt(e) {
  const ratio = (e.clientX-cursor.getBoundingClientRect().left-left)/span;
  selectPoint(Math.round(Math.min(1,Math.max(0,ratio))*(days-1)));
}
cursor.oninput = () => selectPoint(+cursor.value);
cursor.onpointermove = pointAt;
cursor.onpointerdown = e => {
  e.preventDefault();
  cursor.focus({preventScroll:true});
  cursor.setPointerCapture(e.pointerId);
  pointAt(e);
};
all("[data-days]").forEach(button => button.onclick = () => {
  days = +button.dataset.days;
  all("[data-days]").forEach(b=>b.setAttribute("aria-pressed",b===button));
  cursor.value = days-1;
  chart();
});
new ResizeObserver(chart).observe($(".plot"));

function radar() {
  const coords = (i, radius) => {
    const angle = 2*Math.PI*i/5;
    return [Math.sin(angle)*radius, -Math.cos(angle)*radius];
  };
  const poly = r => names.map((_,i)=>coords(i,r)).join(" ");
  const marks = player.modes.map(([won,n],i)=>coords(i,80*won/n));
  $(".radar svg").innerHTML = `<g stroke="#484f60" fill="none">
    ${[20,40,60,80].map(r=>`<polygon points="${poly(r)}"/>`).join("")}
    ${names.map((_,i)=>`<path d="M0 0L${coords(i,80)}"/>`).join("")}</g>
    <polygon points="${marks.join(" ")}" stroke="#b899ff" stroke-width="2" fill="#aa83ff42"/>
    ${marks.map(([x,y])=>`<circle cx="${x}" cy="${y}" r="5" fill="#d2bdff" />`).join("")}`;
  all(".radar button").forEach(b=>b.remove());
  names.forEach((name,i)=>{
    const button = document.createElement("button");
    const [x,y] = coords(i,1);
    button.style.left = 50+x*40+"%";
    button.style.top = 50+y*41+"%";
    button.textContent = name;
    button.onclick = () => selectMode(i);
    $(".radar").append(button);
  });
  selectMode(mode);
}

function selectMode(i) {
  mode = i;
  const [won,n] = player.modes[i];
  all(".radar button").forEach((b,j)=>b.setAttribute("aria-pressed",i===j));
  all(".radar circle").forEach((dot,j)=>{
    dot.setAttribute("fill", i===j?"#ffcd53":"#d2bdff");
    dot.setAttribute("r",i===j?7:4);
  });
  $(".mode-note").textContent = `${names[i]} · ${won}/${n} victoires (${number(100*won/n)} %)`;
}
$(".radar svg").onclick = e => {
  const p = new DOMPoint(e.clientX,e.clientY).matrixTransform(e.currentTarget.getScreenCTM().inverse());
  selectMode((Math.round(Math.atan2(p.x,-p.y)*5/(2*Math.PI))+5)%5);
};

function dashboard() {
  calculate();
  $(".rail h2").textContent = player === players[0] ? "Mon espace" : player.name+" · "+player.tag;
  $(".heading h1").textContent = player === players[0] ? "Tableau de bord" : "Profil de "+player.name;
  const labels = player === players[0]
    ? ["Tableau de bord","Mon profil","Mes trophées","Mon classé","Mon club","Mes récapitulatifs"]
    : ["Vue d’ensemble","Son profil","Ses trophées","Son classé","Son club","Ses récapitulatifs"];
  all(".rail nav a").slice(0,6).forEach((a,i)=>a.lastChild.textContent=labels[i]);
  $(".avatar").innerHTML = `<img alt="" src="${player.avatar}">`;
  $(".identity strong").textContent = player.name;
  $(".identity").setAttribute("aria-label","Profil de "+player.name);
  metrics();
  cursor.max = days-1;
  cursor.value = Math.floor((days-1)*.69);
  chart();
  $("#arc").setAttribute("stroke-dasharray",`${(player.elo-9000)/500*77.78} 100`);
  $(".elo").textContent = number(player.elo)+" ELO";
  $(".goal").textContent = `${9500-player.elo} ELO avant Maîtres II`;
  $(".portraits").innerHTML = picks.slice(0,3).map(([name,id,n,gain]) =>
    `<button data-open="pick-${id}"><span class="art"><img src="${portrait(id)}" alt=""></span>
      <span class="row"><strong>${name}</strong>${delta(gain)}</span><small>${n} parties</small></button>`).join("");
  radar();
  $(".summary").textContent = `${player.name} · ${games} parties archivées du 7 au 13 décembre · ${decisive} résultats décisifs`;
  const values = [wins,decisive-wins,player.draws,player.unknown];
  const styles = ["green","red","gold","soft"].map(c=>"var(--"+c+")");
  $(".breakdown").replaceChildren();
  $(".legend").replaceChildren();
  values.forEach((n,i)=>{
    const bar = document.createElement("span");
    bar.style.backgroundColor = styles[i];
    bar.style.flex = n;
    $(".breakdown").append(bar);
    const label = document.createElement("span");
    label.style.setProperty("--tone",styles[i]);
    label.textContent = n+" "+counts[i].toLowerCase();
    $(".legend").append(label);
  });
}

function highlight() {
  const hash = location.hash || "#accueil";
  all("nav a").forEach(a => {
    if (a.hash===hash) a.setAttribute("aria-current","location");
    else a.removeAttribute("aria-current");
  });
}
window.addEventListener("hashchange",highlight);
highlight();
dashboard();

// Les panneaux ne portent que sur les deux profils et le club de démonstration.
const content = $(".content");
const club = '<img src="assets/8000000.png" alt=""><strong>Éclipse</strong> #Y2G08';
const playerRow = p => `<img alt="" src="${p.avatar}"><strong>${p.name}</strong> ${p.tag}`;
const action = (id,label) => `<button data-open="${id}">${label}</button>`;
const menu = () => '<div class="list">'+$(".rail nav").innerHTML+$(".rail > a:last-child").outerHTML+'</div>';
const profileList = () => players.map((p,i)=>action("player-"+i,playerRow(p))).join("");

function show(title,html) {
  $("#modal-title").textContent = title;
  content.innerHTML = html;
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
  (content.querySelector("input") || $(".close")).focus();
}
$(".close").onclick = () => dialog.close();
dialog.onclick = e => {
  if (e.target.closest("a")) dialog.close();
};

function table(headers, rows) {
  return `<table><thead><tr>${headers.map(h=>`<th scope="col">${h}</th>`).join("")}</tr></thead>
    <tbody>${rows.map(row=>"<tr>"+row.map(v=>"<td>"+v+"</td>").join("")+"</tr>").join("")}</tbody></table>`;
}
const normalize = text => text.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g,"").trim();

function search() {
  const links = all(".rail nav a").slice(1).map(a=>a.outerHTML).join("");
  show("Recherche",`<input type="search" aria-label="Nom ou tag" placeholder="Nom ou tag">
    <div class="list">${profileList()}${action("club",club)}
    ${picks.map(([name,id])=>action("pick-"+id,`<img src="${portrait(id)}" alt="">${name}`)).join("")}
    ${links}</div><p role="status"></p>`);
  const results = all(".content .list > *");
  $(".content input").oninput = e => {
    const query = normalize(e.target.value);
    results.forEach(row=>row.hidden=!normalize(row.textContent).includes(query));
    $(".content [role=status]").textContent = results.every(row=>row.hidden) ? "Aucun résultat dans la démo." : "";
  };
}

function brawlers() {
  show("Brawlers",`<input type="search" aria-label="Filtrer par nom" placeholder="Filtrer par nom">
    ${table(["Brawler","Parties","Gain"].map((label,i)=>`<button data-sort="${[0,2,3][i]}">${label} ${icon("sort")}</button>`),[])}
    <p role="status"></p><p>Gains nets en trophées du 7 au 13 décembre.</p>`);
  let key = 3, direction = -1;
  function sort() {
    const query = normalize($(".content input").value);
    const rows = picks.filter(row=>normalize(row[0]).includes(query)).sort((a,b)=>
      direction*(key===0 ? a[0].localeCompare(b[0],"fr") : a[key]-b[key]));
    all("[data-sort]").forEach(b=>b.parentElement.setAttribute("aria-sort",
      +b.dataset.sort!==key ? "none" : direction===1 ? "ascending" : "descending"));
    $(".content tbody").innerHTML = rows.map(([name,id,n,g])=>
      `<tr><td>${action("pick-"+id,name)}</td><td>${n}</td><td>${signed(g)}</td></tr>`).join("");
    $(".content [role=status]").textContent = rows.length ? "" : "Aucun brawler trouvé.";
  }
  all("[data-sort]").forEach(b=>b.onclick=()=>{
    const next = +b.dataset.sort;
    direction = next===key ? -direction : next===0 ? 1 : -1;
    key = next;
    sort();
  });
  $(".content input").oninput = sort;
  sort();
}

function openPanel(id) {
  const index = +id.split("-")[1];
  if (id.startsWith("player-")) {
    player = players[index];
    dashboard();
    dialog.close();
    location.hash = "accueil";
    $("#accueil").focus();
    return;
  }
  if (id.startsWith("stat-")) {
    const [,label,n,d,detail] = stats[index];
    return show(label,`<strong>${player.name} · ${display(index,n)} (${signed(d)}${index===2?" pts":""})</strong><p>${detail}</p>
      <div class="list">${action("bilan","Bilan de la semaine "+icon("arrow"))}</div>`);
  }
  if (id.startsWith("pick-")) {
    const [name, ,n,gain] = picks.find(row=>row[1]===index);
    return show(name,`<div class="entry"><img src="${portrait(index)}" alt=""><strong>${n} parties · ${signed(gain)} trophées</strong></div>
      <p>${player.name} · Semaine du 7 au 13 décembre</p><div class="list">${action("liste","Tous les brawlers "+icon("arrow"))}</div>`);
  }
  switch(id) {
    case "menu": return show("Navigation",menu());
    case "liste": return brawlers();
    case "recherche": return search();
    case "profil": return show("Profil sélectionné",`<div class="entry">${playerRow(player)}</div>
      <strong>${number(player.total)} trophées · Maîtres I</strong><div class="list">${action("club",club)}${action("joueurs","Changer de joueur "+icon("arrow"))}</div>`);
    case "club": return show("Club de "+player.name,`<div class="entry">${club}</div><p>Membres de la démo · Sélectionner un joueur</p><div class="list">${profileList()}</div>`);
    case "clubs": return show("Clubs",`<div class="list">${action("club",club)}</div>`);
    case "joueurs": return show("Sélectionner un joueur",`<div class="list">${profileList()}</div>`);
    case "releves": return show("Relevés · "+days+" jours",table(["Date","Trophées"],points.map(([,,v,d])=>[d,number(v)])));
    case "modes-list": return show("Taux de victoire",`<p>Radar de 0 à 100 % · Victoires sur résultats décisifs</p>`+
      table(["Mode","Résultats","Taux"],player.modes.map(([won,n],i)=>[names[i],won+"/"+n,number(100*won/n)+" %"])));
    case "rang": return show("Maîtres I",`<p>${player.name} · 13 décembre</p><strong>${number(player.elo)} ELO</strong>
      <label>Progression vers Maîtres II · ${(player.elo-9000)/5} %
      <progress value="${player.elo-9000}" max="500"></progress></label>
      <p>Pour la démo, l’anneau représente l’intervalle fictif de 9 000 à 9 500 ELO.</p>`);
    case "bilan": return show("Bilan de "+player.name,`<strong>7 – 13 décembre 2026 · ${games} parties</strong>
      <p>${number(rate)} % de victoires sur ${decisive} résultats décisifs. Les égalités et les résultats inconnus sont exclus du taux.</p>
      ${table(["Résultat","Parties"],counts.map((label,i)=>[label,[wins,decisive-wins,player.draws,player.unknown][i]]))}
      <p>${signed(stats[0][3])} trophées · ${signed(stats[3][3])} trophées de prestige</p>`);
  }
}

document.addEventListener("click",e=>{
  const button = e.target.closest("[data-open]");
  if (button) return openPanel(button.dataset.open);
  const a = e.target.closest("a");
  if (!a) return;
  const id = a.hash.slice(1);
  if (["club","clubs","profil","joueurs"].includes(id)) {
    e.preventDefault();
    openPanel(id);
  }
  if (id==="atelier") $("#atelier").open = true;
});
document.addEventListener("keydown",e=>{
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==="k") {
    e.preventDefault();
    search();
  }
});

function state(id) {
  all("[data-state]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.state===id));
  $(".example").innerHTML = {
    loading:'Chargement des relevés…<div class="skeleton"></div><div class="skeleton"></div>',
    empty:'Aucune partie archivée pour cette semaine.',
    error:'<p class="error">Relevés indisponibles.</p><button class="text">Réessayer la simulation</button>'
  }[id];
  const retry = $(".example button");
  if (retry) retry.onclick=()=>{
    state("loading");
    $("[data-state=loading]").focus();
  };
}
all("[data-state]").forEach(b=>b.onclick=()=>state(b.dataset.state));
$("#atelier").ontoggle = e=>{ if (e.target.open) state("loading"); };
