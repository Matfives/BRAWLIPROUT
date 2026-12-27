// Primitives SVG communes au tableau de bord et aux pages de statistiques.
window.brawlCharts = (() => {
  "use strict";
  const svgNS = "http://www.w3.org/2000/svg";
  function svg(parent, tag, attributes = {}, text) {
    const node = document.createElementNS(svgNS, tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    parent.append(node);
    return node;
  }

  // Les indices de jour viennent de Paris, indépendamment du fuseau du navigateur.
  function lines(target, points, floor, color, id) {
    const gradient = svg(svg(target, "defs"), "linearGradient", {id, x2:0, y2:1});
    svg(gradient, "stop", {"stop-color":color, "stop-opacity":.32});
    svg(gradient, "stop", {offset:1, "stop-color":color, "stop-opacity":.01});
    // Une absence de relevé représente une variation visuelle nulle.
    // Les coordonnées de sélection et les relevés restent ceux du serveur.
    const trace = [];
    let lastDay;
    for (const [x, y, day] of points) {
      const previous = trace.at(-1);
      if (previous && day > lastDay + 1) {
        const [px, py] = previous;
        trace.push([x - (x - px) / (day - lastDay), py]);
      }
      if (y !== null || previous) trace.push([x, y ?? previous[1]]);
      lastDay = day;
    }
    if (trace.length < 2) return;
    const path = "M" + trace.join("L");
    svg(target, "path", {d:path + "V" + floor + "H" + trace[0][0] + "Z", fill:"url(#" + id + ")"});
    svg(target, "path", {d:path, fill:"none", stroke:color, pathLength:1, class:"db-trace",
      "stroke-width":id==="db-fill" ? 3 : 2, "stroke-linejoin":"round", "vector-effect":"non-scaling-stroke"});
  }

  function spark(node) {
    const data = JSON.parse(node.dataset.series);
    // Le zéro des mini-courbes d’activité ne participe pas au calcul du taux.
    const activity = node.dataset.name === "games";
    if (activity && data.every(value => value === null)) return;
    const points = data.map((item, i) => Array.isArray(item) ? [item[0],item[1],item[3]] : [i,activity ? item ?? 0 : item,i]);
    const values = points.map(p=>p[1]).filter(v=>v!==null);
    if (!values.length || points.at(-1)[0] === points[0][0]) return;
    const min = Math.min(...values), max = Math.max(...values);
    const coords = points.map(([t,v,day])=>[
      3 + 94*(t-points[0][0])/(points.at(-1)[0]-points[0][0]),
      v === null ? null : max===min ? 22 : 39-34*(v-min)/(max-min), day
    ]);
    node.setAttribute("viewBox","0 0 100 46");
    node.setAttribute("preserveAspectRatio","none");
    const id = "db-spark-" + node.dataset.name;
    if (node.dataset.name !== "wins") {
      lines(node, coords, 46, "currentColor", id);
      return;
    }
    // Une journée sans décision ne relie pas deux taux mesurés.
    let segment = [];
    function flush() {
      if (segment.length === 1) {
        const [cx, cy] = segment[0];
        svg(node, "circle", {cx, cy, r: 2, fill: "currentColor"});
      } else if (segment.length) {
        lines(node, segment, 46, "currentColor", id + "-" + segment[0][2]);
      }
      segment = [];
    }
    for (const point of coords) {
      if (point[1] === null) flush();
      else segment.push(point);
    }
    flush();
  }

  document.querySelectorAll(".db-spark").forEach(spark);
  function scrub(plot, cursor, positions, select) {
    function pointAt(e) {
      const coords = positions();
      if (!coords || plot.hidden) return;
      const x = e.clientX-plot.getBoundingClientRect().left;
      // Les relevés sont ordonnés. Garder les points exacts même sur les longues séries.
      let lo = 0, hi = coords.length - 1;
      while (lo < hi) {
        const mid = (lo + hi) >>> 1;
        if (coords[mid][0] < x) lo = mid + 1;
        else hi = mid;
      }
      const nearest = lo && x-coords[lo-1][0] <= coords[lo][0]-x ? lo-1 : lo;
      if (nearest!==Number(cursor.value)) select(nearest);
    }
    cursor.addEventListener("input",()=>select(+cursor.value));
    cursor.addEventListener("pointerdown",e=>{
      e.preventDefault();
      cursor.focus({preventScroll:true});
      cursor.setPointerCapture(e.pointerId);
      pointAt(e);
    });
    cursor.addEventListener("pointermove",pointAt);
  }
  return {svg, lines, scrub};
})();

// Conserver les segments, cibles et passages de prestige du rendu serveur.
document.querySelectorAll(".chart-scroll").forEach((plot,id)=>{
  const cursor = plot.querySelector("input");
  if (!cursor) return;
  const {svg,scrub} = window.brawlCharts;
  const drawing = plot.querySelector("svg");
  const points = [...drawing.querySelectorAll(".chart-point")];
  const tip = plot.querySelector("output");
  const box = drawing.viewBox.baseVal;
  const width = box.width, left = Number(drawing.querySelector(".chart-grid").getAttribute("x1"));
  const bottom = Number(drawing.querySelector(".chart-grid").getAttribute("y1"));
  const fill = "curve-shade-"+id;
  const gradient = svg(svg(drawing,"defs"),"linearGradient",{id:fill,x2:0,y2:1});
  svg(gradient,"stop",{"stop-color":"var(--accent)","stop-opacity":.28});
  svg(gradient,"stop",{offset:1,"stop-color":"var(--accent)","stop-opacity":.01});
  for (const line of drawing.querySelectorAll("polyline")) {
    const first = line.points.getItem(0);
    const area = svg(drawing,"path",{d:"M"+line.getAttribute("points")+"V"+bottom+"H"+first.x+"Z",fill:"url(#"+fill+")"});
    line.before(area);
    line.setAttribute("pathLength",1);
  }
  const marker = svg(drawing,"line",{class:"chart-guide",y1:10,y2:bottom});
  const axes = [...drawing.querySelectorAll("text")];
  let coords, current;
  function select(index) {
    if (current) current.classList.remove("selected");
    current=points[index];
    current.classList.add("selected");
    const x = current.cx.baseVal.value;
    marker.setAttribute("x1",x);
    marker.setAttribute("x2",x);
    cursor.value=index;
    tip.textContent=current.querySelector("title").textContent;
    cursor.setAttribute("aria-valuetext",tip.textContent);
    const [left,y]=coords[index];
    tip.style.left=Math.max(0,Math.min(left-tip.offsetWidth/2,plot.clientWidth-tip.offsetWidth))+"px";
    tip.style.top=(y>tip.offsetHeight+12 ? y-tip.offsetHeight-12 : y+12)+"px";
  }
  function resize() {
    const w=drawing.clientWidth,h=drawing.clientHeight;
    if (!w || !h) return;
    const inset=Math.max(0,60-left*w/width);
    const sx=(w-inset)/width,sy=h/box.height;
    drawing.setAttribute("viewBox",[-inset/sx,0,w/sx,box.height].join(" "));
    coords=points.map(p=>{
      const x=p.cx.baseVal.value, y=p.cy.baseVal.value;
      p.setAttribute("transform","translate("+x+" "+y+") scale("+1/sx+" "+1/sy+") translate("+(-x)+" "+(-y)+")");
      return [x*sx+inset,y*sy];
    });
    let previous=-Infinity;
    for(const axis of axes) {
      const x=axis.x.baseVal.getItem(0).value, y=axis.y.baseVal.getItem(0).value;
      const label=y>bottom;
      const offset=label ? Math.max(0,Math.min(w-100,x*sx+inset-50))+50 : x*sx+inset;
      axis.setAttribute("transform","translate("+(offset-inset)/sx+" "+y+") scale("+1/sx+" "+1/sy+") translate("+(-x)+" "+(-y)+")");
      if(label) {
        const hide=offset-previous<(axis.textContent.length>10?125:84);
        axis.style.display=hide?"none":"";
        if (!hide) previous=offset;
      }
    }
    select(Number(cursor.value));
  }
  drawing.setAttribute("preserveAspectRatio","none");
  plot.classList.add("explore");
  plot.removeAttribute("tabindex");
  cursor.value=cursor.max;
  cursor.hidden=tip.hidden=false;
  scrub(plot,cursor,()=>coords,select);
  resize();
  new ResizeObserver(resize).observe(plot);
});
