const search = document.querySelector("[data-club-search]");
search?.addEventListener("submit", () => {
  search.querySelector("button").textContent = "Recherche…";
});
window.addEventListener("pageshow", () => {
  if (search) search.querySelector("button").textContent = "Rechercher";
});
document.querySelector("#club-filter")?.addEventListener("input", (event) => {
  const value = event.target.value.trim().toLocaleLowerCase("fr");
  let found = false;
  for (const row of document.querySelectorAll("[data-member]")) {
    row.hidden = !row.dataset.member.toLocaleLowerCase("fr").includes(value);
    found ||= !row.hidden;
  }
  document.querySelector("#club-empty").hidden = found;
});
