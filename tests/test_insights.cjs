const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(require.resolve("../app/static/insights.js"), "utf8");

function render(name, data) {
  const traces = [];
  const node = () => ({
    setAttribute(k,v) { this[k] = v; },
    append(child) { if (child.class === "db-trace") traces.push(child.d); }
  });
  const spark = {...node(), dataset:{name, series:JSON.stringify(data)}};
  const document = {
    createElementNS: node,
    querySelectorAll: selector => selector === ".db-spark" ? [spark] : []
  };
  vm.runInNewContext(source, {window:{}, document});
  return traces;
}

test("les jours sans activité reviennent à zéro sans modifier la série", () => {
  for (const kind of ["games","wins"]) {
    const data = [80,null,40];
    assert.deepEqual(render(kind,data), ["M3,5L50,39L97,22"]);
    assert.deepEqual(data,[80,null,40]);
  }
  assert.deepEqual(render("wins",[null,null]),[]);
});

test("trophées et prestige restent au dernier total entre deux relevés", () => {
  for (const kind of ["cup","prestige"]) {
    assert.deepEqual(render(kind,[[0,700,"",1],[4,900,"",5]]),["M3,39L73.5,39L97,5"]);
    assert.deepEqual(render(kind,[[0,700,"",1],[1,null,"",2],[2,900,"",3]]),["M3,39L50,39L97,5"]);
  }
});
