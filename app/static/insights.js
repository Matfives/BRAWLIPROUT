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

  document.querySelectorAll(".db-spark").forEach(spark);
  return {svg, lines};
})();
