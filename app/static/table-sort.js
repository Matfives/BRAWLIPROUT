const frenchNames = new Intl.Collator("fr");

for (const table of document.querySelectorAll("table[data-sortable]")) {
  const head = table.tHead;
  const body = table.tBodies[0];
  head.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-sort-type]");
    if (!button) return;

    const column = button.closest("th");
    const ascending = column.getAttribute("aria-sort") !== "ascending";
    const numeric = button.dataset.sortType === "number";
    const rows = Array.from(body.rows, (row) => {
      const key = row.cells[column.cellIndex].dataset.sortValue;
      const value = key === "" ? null : numeric ? Number(key) : key;
      return { row, value };
    });

    rows.sort((a, b) => {
      if (a.value === null) return b.value === null ? 0 : 1;
      if (b.value === null) return -1;
      const order = numeric ? a.value - b.value : frenchNames.compare(a.value, b.value);
      return ascending ? order : -order;
    });

    body.append(...rows.map(({ row }) => row));
    head.querySelector("[aria-sort]")?.removeAttribute("aria-sort");
    const comparison = table.closest("#comparaison-brawlers");
    if (comparison) {
      comparison.querySelector(".comparison-order [aria-current]")?.removeAttribute("aria-current");
      const status = comparison.querySelector("[data-local-order]");
      if (status) status.textContent = "Tri de ce tableau · " + button.textContent.trim() +
        (ascending ? " · croissant" : " · décroissant");
    }
    column.setAttribute("aria-sort", ascending ? "ascending" : "descending");
  });
}

const options = document.querySelector(".ranked-options");
if (options && window.matchMedia("(min-width: 960px)").matches) options.open = true;
