const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(require.resolve("../app/static/insights.js"), "utf8");

function render(name, data) {
  const traces = [];
  const node = () => ({
    setAttribute(k,v) { this[k] = v; },
    append(child) { if (child.class === "db-trace") traces.push(child.d); if (child.r) traces.push([child.cx,child.cy]); }
  });
  const spark = {...node(), dataset:{name, series:JSON.stringify(data)}};
  const document = {
    createElementNS: node,
    querySelectorAll: selector => selector === ".db-spark" ? [spark] : []
  };
  vm.runInNewContext(source, {window:{}, document});
  return traces;
}

test("les jours sans partie archivée reviennent à zéro", () => {
  assert.deepEqual(render("games",[80,null,40]), ["M3,5L50,39L97,22"]);
  assert.deepEqual(render("games",[null,null]),[]);
});

test("une absence de décision est distincte d’un taux mesuré à zéro", () => {
  assert.deepEqual(render("wins",[null,null]),[]);
  assert.deepEqual(render("wins",[null,0,null]),[[50,22]]);
  assert.deepEqual(render("wins",[80,null,0]),[[3,5],[97,39]]);
  assert.deepEqual(render("wins",[80,0,null,0,80]),["M3,5L26.5,39","M73.5,39L97,5"]);
});

test("trophées et prestige restent au dernier total entre deux relevés", () => {
  for (const kind of ["cup","prestige"]) {
    assert.deepEqual(render(kind,[[0,700,"",1],[4,900,"",5]]),["M3,39L73.5,39L97,5"]);
    assert.deepEqual(render(kind,[[0,700,"",1],[1,null,"",2],[2,900,"",3]]),["M3,39L50,39L97,5"]);
  }
});
