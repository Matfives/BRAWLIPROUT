(() => {
  "use strict";
  const root = document.querySelector(".db");
  const find = selector => root.querySelector(selector);
  const all = selector => [...root.querySelectorAll(selector)];
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const format = new Intl.NumberFormat("fr-FR", {maximumFractionDigits: 1});
  const number = value => format.format(value);
  const clamp = (n, low, high) => Math.min(high, Math.max(low, n));
  const svgNS = "http://www.w3.org/2000/svg";

  function element(tag, text) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function svg(parent, tag, attributes = {}, text) {
    const node = document.createElementNS(svgNS, tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    parent.append(node);
    return node;
  }

  function segment(key, onChange) {
    const controls = all("[data-" + key + "]");
    controls.forEach(button => button.addEventListener("click", () => {
      controls.forEach(b => b.setAttribute("aria-pressed", b === button));
      onChange(button.dataset[key]);
    }));
  }

  // Les indices de jour viennent de Paris, indépendamment du fuseau du navigateur.
  function lines(target, points, floor, color, id) {
    const gradient = svg(svg(target, "defs"), "linearGradient", {id, x2:0, y2:1});
    svg(gradient, "stop", {"stop-color":color, "stop-opacity":.32});
    svg(gradient, "stop", {offset:1, "stop-color":color, "stop-opacity":.01});
    const groups = [];
    let lastDay;
    for (const [x, y, day] of points) {
      if (y === null) {
        lastDay = undefined;
        continue;
      }
      if (lastDay === undefined || day > lastDay + 1) groups.push([]);
      groups.at(-1).push([x, y]);
      lastDay = day;
    }
    for (const group of groups) {
      if (group.length === 1) {
        svg(target, "circle", {cx:group[0][0], cy:group[0][1], r:3, fill:color});
        continue;
      }
      const path = "M" + group.join("L");
      svg(target, "path", {d:path + "V" + floor + "H" + group[0][0] + "Z", fill:"url(#" + id + ")"});
      svg(target, "path", {d:path, fill:"none", stroke:color, pathLength:1, class:"db-trace",
        "stroke-width":id==="db-fill" ? 3 : 2, "stroke-linejoin":"round", "vector-effect":"non-scaling-stroke"});
    }
  }

  function spark(node) {
    const data = JSON.parse(node.dataset.series);
    const points = data.map((item, i) => Array.isArray(item) ? [item[0],item[1],item[3]] : [i,item,i]);
    const values = points.map(p=>p[1]).filter(v=>v!==null);
    if (values.length < 2 || points.at(-1)[0] === points[0][0]) return;
    const min = Math.min(...values), max = Math.max(...values);
    const coords = points.map(([t,v,day])=>[
      3 + 94*(t-points[0][0])/(points.at(-1)[0]-points[0][0]),
      v === null ? null : max===min ? 22 : 39-34*(v-min)/(max-min), day
    ]);
    node.setAttribute("viewBox","0 0 100 46");
    node.setAttribute("preserveAspectRatio","none");
    lines(node, coords, 46, "currentColor", "db-spark-"+node.dataset.name);
  }

  function curve() {
    const charts = JSON.parse(find(".db-history").dataset.charts);
    const plot = find(".db-plot"), drawing = find("#db-curve");
    const cursor = find(".db-plot input"), tip = find(".db-tip");
    const empty = find("#db-no-curve");
    let samples, coords, index, marker, dot;

    function select(i) {
      index = i;
      const [,value,label] = samples[i], [x,y] = coords[i];
      cursor.value = i;
      cursor.setAttribute("aria-valuetext", label+" · "+number(value)+" trophées");
      marker.setAttribute("transform","translate("+x+" 0)");
      dot.setAttribute("cy",y);
      tip.replaceChildren(label.slice(0,5)+" · "+label.slice(11),element("strong",number(value)));
      tip.style.left = clamp(x>tip.offsetWidth+58 ? x-tip.offsetWidth-12 : x+12,0,plot.clientWidth-tip.offsetWidth)+"px";
      tip.style.top = (y>=tip.offsetHeight+12 ? y-tip.offsetHeight-12 : y+12)+"px";
    }

    function draw() {
      if (plot.hidden || !drawing.clientWidth) return;
      const width = drawing.clientWidth, floor = drawing.clientHeight-28;
      const values = samples.map(p=>p[1]);
      const low = Math.min(...values), high = Math.max(...values);
      const rawStep = Math.max(1,(high-low)/4);
      const scale = 10 ** Math.floor(Math.log10(rawStep));
      const step = Math.ceil(Math.ceil(rawStep/scale*2)*scale/2);
      const base = Math.max(0, Math.floor(low/step)*step-(high===low ? step : 0));
      const rows = Math.max(2,Math.ceil((high-base)/step));
      const left = Math.max(46,number(base+step*rows).length*7+8);
      const span = width-left-20;
      const y = n => floor - (n-base)/(rows*step)*(floor-12);
      const duration = samples.at(-1)[0]-samples[0][0];
      coords = samples.map(([t,v,,day])=>[left + (duration ? (t-samples[0][0])/duration : .5)*span,y(v),day]);
      drawing.replaceChildren();
      for (let i=0; i<=rows; i++) {
        const value = base+i*step;
        svg(drawing,"text",{x:0,y:y(value)+4},number(value));
        svg(drawing,"path",{d:"M"+left+" "+y(value)+"h"+span,stroke:"#373b45","stroke-dasharray":"4 4"});
      }
      const sameDay = samples[0][3]===samples.at(-1)[3];
      let priorX = -Infinity;
      coords.forEach(([x],i)=>{
        if (i<coords.length-1 && (x-priorX<Math.max(58,span/6) || coords.at(-1)[0]-x<56)) return;
        svg(drawing,"text",{x,y:floor+24,"text-anchor":"middle"},sameDay ? samples[i][2].slice(11) : samples[i][2].slice(0,5));
        priorX=x;
      });
      lines(drawing,coords,floor,"#ffcd53","db-fill");
      marker = svg(drawing,"g",{});
      svg(marker,"path",{d:"M0 5V"+floor,stroke:"#ffcd53","stroke-dasharray":"4 4"});
      dot = svg(marker,"circle",{r:6,fill:"#ffcd53",stroke:"#181b22","stroke-width":3});
      select(index);
    }

    function period(days) {
      const chart = charts[days];
      samples = chart.points;
      const range = find("#db-range");
      const delta = chart.delta;
      if (delta===null) range.textContent = "Sur "+days+" jours";
      else {
        const change = element("strong",(delta>0?"+":"")+number(delta));
        change.className = delta<0 ? "loss" : delta===0 ? "flat" : "";
        const first = samples[0][2].slice(0,5), last = samples.at(-1)[2].slice(0,5);
        range.replaceChildren(change," · "+first+" – "+last);
      }
      const body = find("#db-readings tbody");
      body.replaceChildren();
      for (const [,value,date] of samples) {
        const row = body.insertRow();
        row.insertCell().textContent=date;
        row.insertCell().textContent=number(value);
      }
      find('[data-open="db-readings"]').disabled = !samples.length;
      plot.hidden = samples.length<2;
      empty.hidden = !plot.hidden;
      if (plot.hidden) {
        empty.textContent = samples.length ? "Premier relevé · "+number(samples[0][1])+" trophées le "+samples[0][2]+". Un deuxième point permettra de tracer la courbe." :
          "Aucun relevé sur cette période. La courbe apparaîtra après deux relevés de trophées.";
        return;
      }
      index = Math.floor((samples.length-1)*.7);
      cursor.max = samples.length-1;
      draw();
    }

    function pointAt(e) {
      if (!coords || plot.hidden) return;
      const x = e.clientX-plot.getBoundingClientRect().left;
      let nearest = 0;
      coords.forEach(([px],i)=>{
        if (Math.abs(px-x)<Math.abs(coords[nearest][0]-x)) nearest=i;
      });
      if (nearest!==index) select(nearest);
    }
    cursor.addEventListener("input",()=>select(+cursor.value));
    cursor.addEventListener("pointerdown",e=>{
      e.preventDefault();
      cursor.focus({preventScroll:true});
      cursor.setPointerCapture(e.pointerId);
      pointAt(e);
    });
    cursor.addEventListener("pointermove",pointAt);
    segment("days",period);
    period(30);
    new ResizeObserver(draw).observe(plot);
  }

  function radar() {
    const panel = find(".db-radar"), note = find(".db-mode-note");
    let kind = "trophees", period = "7";
    function draw() {
      const group = kind+"-"+period;
      all("[data-group]").forEach(table=>table.hidden=table.dataset.group!==group);
      const rows = all('[data-group="'+group+'"] tbody tr');
      const available = rows.filter(row=>row.dataset.rate!=="").slice(0,5);
      const count = available.length;
      panel.replaceChildren();
      note.replaceChildren();
      find('[data-open="db-mode-table"]').disabled=!rows.length;
      if (count < 3) {
        panel.classList.add("sparse");
        panel.append(element("p",rows.length ? "Trois modes avec résultats décisifs sont nécessaires au radar." : "Aucune partie archivée sur cette période."));
        for (const row of available) {
          const label = row.cells[0].cloneNode(true);
          const line = element("div");
          line.append(label.firstElementChild || label.textContent, " · "+row.cells[3].textContent+" ("+row.cells[2].textContent+")");
          panel.append(line);
        }
        return;
      }
      panel.classList.remove("sparse");
      const drawing = svg(panel,"svg",{viewBox:"-110 -110 220 220","aria-hidden":true});
      const coords = (i,r) => [Math.sin(2*Math.PI*i/count)*r,-Math.cos(2*Math.PI*i/count)*r];
      const grid = svg(drawing,"g",{stroke:"#484f60",fill:"none"});
      for (const r of [20,40,60,80]) svg(grid,"polygon",{points:available.map((_,i)=>coords(i,r)).join(" ")});
      available.forEach((_,i)=>svg(grid,"path",{d:"M0 0L"+coords(i,80)}));
      const points = available.map((row,i)=>coords(i,Number(row.dataset.rate)*.8));
      svg(drawing,"polygon",{points:points.join(" "),stroke:"#b899ff","stroke-width":2,fill:"#aa83ff42",class:"db-poly"});
      const buttons = [], dots = [];
      const tip = element("span");
      tip.className = "db-mode-tip";
      tip.setAttribute("aria-hidden","true");
      tip.hidden = true;
      panel.append(tip);
      let selected;
      function select(i, show = true) {
        tip.hidden = !show;
        if (selected === i) return;
        selected = i;
        buttons.forEach((button,j)=>{
          button.setAttribute("aria-pressed",i===j);
          dots[j].setAttribute("fill",i===j?"#ffcd53":"#d2bdff");
          dots[j].setAttribute("r",i===j?6:4);
        });
        const cells = available[i].cells;
        const link = cells[0].querySelector("a");
        tip.textContent = cells[1].textContent+" parties · "+cells[2].textContent.split("/")[1]+" décisives";
        note.replaceChildren(link ? link.cloneNode(true) : cells[0].textContent.trim(),
          " · "+cells[3].textContent+" · "+cells[1].textContent+" parties",
          element("span",cells[2].textContent+" victoires / résultats décisifs"));
      }
      available.forEach((row,i)=>{
        const [cx,cy] = points[i];
        dots.push(svg(drawing,"circle",{cx,cy}));
        const [x,y] = coords(i,1);
        const button = element("button",row.cells[0].textContent.trim());
        button.type="button";
        button.style.left = 50+x*38+"%";
        button.style.top = 50+y*41+"%";
        button.setAttribute("aria-describedby","db-mode-detail");
        for (const evt of ["focus","click","pointerenter"]) button.addEventListener(evt,()=>select(i));
        button.onblur = button.onpointerleave = () => {tip.hidden=true;};
        buttons.push(button);
        panel.append(button);
      });
      function at(e) {
        const p = new DOMPoint(e.clientX,e.clientY).matrixTransform(drawing.getScreenCTM().inverse());
        select((Math.round(Math.atan2(p.x,-p.y)*count/(2*Math.PI))+count)%count);
      }
      drawing.addEventListener("click",at);
      drawing.addEventListener("pointermove",at);
      drawing.onpointerleave = () => {tip.hidden=true;};
      panel.onkeydown = e=>{if(e.key==="Escape")tip.hidden=true;};
      select(0, false);
    }
    note.id = "db-mode-detail";
    segment("kind",key=>{kind=key;draw();});
    segment("period",days=>{period=days;draw();});
    draw();
  }

  function counters() {
    if (reduced.matches) return;
    const fields = all(".ux-stat strong").map(node=>{
      const text = node.textContent;
      return {node,text,value:Number(text.replace(/[\s%]/g,"").replace(",","."))};
    }).filter(f=>Number.isFinite(f.value));
    const start = performance.now();
    function tick(now) {
      const t = reduced.matches ? 1 : clamp((now-start)/570,0,1);
      fields.forEach(({node,text,value})=>{
        const n = value*(1-(1-t)**3);
        node.textContent = t===1 ? text : text.includes("%") ? number(n)+" %" : number(Math.round(n));
      });
      if (t<1) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }

  root.classList.add("enhanced");
  all(".db-spark").forEach(spark);
  all("[data-open]").forEach(b=>b.onclick=()=>document.getElementById(b.dataset.open).showModal());
  const more = find("#db-more");
  if (more) more.onclick=()=>{
    const expanded = find("#db-picks").classList.toggle("expanded");
    more.setAttribute("aria-expanded",expanded);
    more.firstChild.textContent = expanded ? "Réduire " : "Tout voir ";
  };
  const form = find(".refresh-form");
  form.addEventListener("submit",()=>{
    form.setAttribute("aria-busy","true");
    form.querySelector("span").textContent="Actualisation…";
  });
  window.addEventListener("pageshow",()=>{
    form.removeAttribute("aria-busy");
    form.querySelector("span").textContent="Actualiser";
  });
  curve();
  radar();
  counters();
})();
