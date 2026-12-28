// Le contenu exporté est limité à la projection anonyme renvoyée sur demande.
(() => {
  "use strict";
  const button = document.querySelector("#ps-export");
  const status = document.querySelector("#ps-status");
  const gold = "#ffcf57", white = "#fafbfe", soft = "#bac4d6";
  const signed = n => n === null ? "—" : (n > 0 ? "+" : "") + n;
  async function render(s) {
    const canvas = document.createElement("canvas");
    canvas.width = 1080;
    canvas.height = 1080;
    const c = canvas.getContext("2d");
    const logo = new Image();
    logo.src = "/static/brand/logo-192.webp";
    await logo.decode();
    const text = (value,x,y,size,color=white,weight=700) => {
      c.fillStyle = color;
      c.font = weight+" "+size+"px 'Segoe UI', sans-serif";
      c.fillText(value,x,y);
    };
    const rect = (x,y,w,h,r,color) => {
      c.fillStyle = color;
      c.beginPath();
      c.roundRect(x,y,w,h,r);
      c.fill();
    };
    const bg = c.createLinearGradient(0,0,1080,1080);
    bg.addColorStop(0,"#282630");
    bg.addColorStop(.55,"#15171e");
    bg.addColorStop(1,"#0f1117");
    rect(0,0,1080,1080,0,bg);
    c.drawImage(logo,52,40,104,104);
    text("BSTracker",170,108,46,gold,800);
    text("SESSION DE JEU",730,99,30,soft);
    text(s.kind,64,244,78);
    text(s.date+"   /   "+(s.line.length===1 ? "Durée inconnue" : s.minutes+" min observées"),66,305,34,soft,500);
    const n = s.wins + s.losses;
    const rate = n ? (100*s.wins/n).toLocaleString("fr-FR",{maximumFractionDigits:1})+" %" : "—";
    const metrics = [["Parties",s.line.length],["Victoires",rate],["Trophées",signed(s.trophies)],["ELO",signed(s.elo)]];
    metrics.forEach(([label,value],i)=>{
      const x = 64 + i*242;
      rect(x,365,226,155,22,"#292d37");
      text(label,x+20,415,28,soft,600);
      text(value,x+20,481,44,i===1 ? gold : white);
    });
    text(s.wins+" V",66,594,39,"#79e3ab");
    text(s.losses+" D",274,594,39,"#ff899b");
    text(s.draws+(s.draws>1?" égalités":" égalité"),485,594,32);
    text(s.unknown+(s.unknown>1?" inconnus":" inconnu"),766,594,32);
    rect(64,640,952,310,25,"#20232c");
    text("Victoires moins défaites",100,703,33);
    text("Solde "+signed(s.line.at(-1)),750,703,32,gold);
    const data = [0,...s.line], low = Math.min(...data), high = Math.max(...data);
    const y = v => 895 - 140*(v-low)/(high-low || 1);
    rect(100,y(0),874,2,0,"#657082");
    c.beginPath();
    data.forEach((v,i)=>c.lineTo(100+874*i/s.line.length,y(v)));
    c.strokeStyle = gold;
    c.lineWidth = 7;
    c.lineJoin = "round";
    c.stroke();
    text("Archives partielles   ·   "+n+" parties décisives   ·   Heure de Paris",64,1022,28,soft,500);
    return new Promise((resolve,reject)=>canvas.toBlob(b=>b ? resolve(b) : reject(), "image/png"));
  }
  button.addEventListener("click", async () => {
    button.disabled = true;
    status.textContent = "Préparation…";
    try {
      const response = await fetch(button.dataset.source, {headers:{"X-BST-Profile":button.dataset.profile},cache:"no-store",redirect:"error",mode:"same-origin"});
      if (!response.ok) throw new Error();
      const blob = await render(await response.json());
      const a = document.createElement("a");
      a.download = "BSTracker-session.png";
      a.href = URL.createObjectURL(blob);
      a.click();
      setTimeout(()=>URL.revokeObjectURL(a.href),30000);
      status.textContent = "Téléchargement lancé.";
    } catch {
      status.textContent = "Export indisponible. Recharge la page et vérifie ton profil.";
    } finally {
      button.disabled = false;
    }
  });
})();
