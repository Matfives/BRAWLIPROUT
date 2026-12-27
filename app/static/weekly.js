(() => {
  const canvas = document.querySelector(".weekly canvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const d = canvas.dataset;
  const url = new URL(d.link, location.origin).href;
  const fileName = d.brand.toLowerCase() + "-" + d.kind + "-" + d.tag.slice(1) + "-" + d.date + ".png";
  const download = document.getElementById("wk-download");
  const feedback = document.getElementById("wk-feedback");
  const field = document.getElementById("wk-link");
  const [title, accent, tint, symbol] = {
    trophees: ["TROPHÉES", "#ffcf54", "#704217", "★"],
    classe: ["CLASSÉ", "#c5a5ff", "#492d85", "◆"],
    club: ["CLUB", "#61f1df", "#075361", "⬡"]
  }[d.kind];

  function picture(src) {
    if (!src) return Promise.resolve(null);
    return new Promise(resolve => {
      const img = new Image();
      const timer = setTimeout(() => resolve(null), 3000);
      img.crossOrigin = "anonymous";
      img.referrerPolicy = "no-referrer";
      img.onload = () => { clearTimeout(timer); resolve(img); };
      img.onerror = () => { clearTimeout(timer); resolve(null); };
      img.src = src;
    });
  }

  function box(x, y, w, h, radius, color) {
    ctx.fillStyle = color;
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(x, y, w, h, radius);
    else ctx.rect(x, y, w, h);
    ctx.fill();
  }

  function label(value, x, y, size, width, color = "#fff", weight = 800) {
    ctx.fillStyle = color;
    ctx.font = weight + " " + size + "px Segoe UI, sans-serif";
    ctx.fillText(value, x, y, width);
  }

  function render(avatar, emblem, logo) {
    const bg = ctx.createLinearGradient(0, 980, 910, 0);
    bg.addColorStop(0, "#101320");
    bg.addColorStop(.52, "#1a1e30");
    bg.addColorStop(1, tint);
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, 1080, 1080);
    ctx.save();
    ctx.translate(902, 318);
    ctx.rotate(.26);
    for (let x = -230; x < 340; x += 94) box(x,-600,49,1000,20,"#ffffff08");
    ctx.restore();
    if (logo) ctx.drawImage(logo,52,43,96,96);
    else label("BS",61,111,54,78,"#f6c344",900);
    label(d.brand,164,111,60,440);
    box(665,55,355,76,38,accent);
    ctx.textAlign = "center";
    label(title,842,108,42,315,"#131626");
    ctx.textAlign = "left";
    label(d.period,62,203,47,630,"#e1e4f2",600);
    if (d.current) label("PROVISOIRE",720,200,40,300,accent);
    const image = avatar;
    box(60,252,152,152,40,accent);
    box(67,259,138,138,34,"#202339");
    if (image) {
      ctx.save();
      ctx.clip();
      ctx.drawImage(image,67,259,138,138);
      ctx.restore();
    } else {
      ctx.textAlign = "center";
      label(symbol,136,365,106,120,accent);
      ctx.textAlign = "left";
    }
    if (emblem) ctx.drawImage(emblem,888,260,134,134);
    label(d.name,244,328,84,emblem ? 625 : 770);
    label(d.tag + "   /   " + d.highlight,246,390,42,emblem ? 625 : 760,accent);
    const unit = d.kind === "classe" ? "ELO" : "TROPHÉES";
    const color = d.delta.startsWith("-") ? "#ff899c" : Number(d.delta) > 0 ? "#70f3b4" : accent;
    label(d.reset ? "Nouvelle saison" : d.delta,56,570,d.reset ? 62 : 144,560,color,900);
    label(d.reset ? "Dernier ELO" : unit + "  ·  " + d.end,63,635,46,540);
    if (d.reset) label(d.end,640,564,90,365);
    ctx.strokeStyle = color;
    ctx.lineWidth = 12;
    ctx.lineCap = ctx.lineJoin = "round";
    for (const line of JSON.parse(d.lines)) {
      ctx.beginPath();
      for (const [x,y] of line) ctx.lineTo(610+x*.4,450+y*.92);
      ctx.stroke();
      const [x,y] = line[line.length-1];
      box(598+x*.4,438+y*.92,24,24,12,color);
    }
    if (d.span) label(d.span,62,679,27,943,"#bdc4d9",600);
    const metrics = [[d.total,d.kind === "club" ? "PARTICIPATIONS" : "PARTIES"],
                     [d.middle,d.kind === "club" ? "ACTIFS" : d.kind === "classe" ? "DÉCISIVES" : "PRESTIGE"],[d.rate,"VIC. / "+d.decisive+" DÉCISIVES"]];
    ctx.textAlign = "center";
    metrics.forEach(([value, name], i) => {
      const x = 60 + i*325;
      box(x,704,310,191,28,"#ffffff10");
      label(value,x+155,800,i === 2 && Number(d.decisive)<5 ? 54 : 72,280);
      label(name,x+155,859,31,270,accent);
    });
    ctx.textAlign = "left";
    label(d.kind === "club" ? "Classé · participations archivées" : "Archives partielles",62,998,33,545,"#bdc4d9",600);
    ctx.textAlign = "right";
    label(d.signature,1020,1001,51,395,"#f6c344");
  }

  function manual() {
    field.value = url;
    field.hidden = false;
    field.select();
    feedback.textContent = "Copie ce lien public ou télécharge la carte.";
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(url);
      feedback.textContent = "Lien public copié.";
    } catch { manual(); }
  }
  document.getElementById("wk-copy").onclick = copy;
  document.getElementById("wk-share").onclick = async () => {
    if (!navigator.share) return copy();
    try {
      await navigator.share({title: d.brand + " · " + title, text: "Mon bilan " + title + " sur " + d.brand, url});
    } catch (error) {
      if (error.name !== "AbortError") manual();
    }
  };
  Promise.all([picture(d.avatar), picture(d.emblem), picture(d.logo)]).then(images => {
    if (images[0]) document.getElementById("wk-avatar").replaceChildren(images[0]);
    render(...images);
    canvas.toBlob(blob => {
      if (!blob) return manual();
      const link = document.createElement("a");
      link.download = fileName;
      link.href = URL.createObjectURL(blob);
      download.disabled = false;
      download.onclick = () => link.click();
    }, "image/png");
  }).catch(manual);
})();
