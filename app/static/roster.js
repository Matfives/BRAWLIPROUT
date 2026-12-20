// Filtre uniquement les cartes déjà présentes. Le formulaire GET reste utilisable sans JS.
(() => {
  const grid = document.querySelector(".roster-grid");
  const tools = document.querySelector(".gallery-tools");
  const search = document.querySelector("#brawler-search");
  const rarity = tools.querySelector("select");
  const status = tools.querySelector("[role=status]");
  const buttons = tools.querySelectorAll("button");
  const key = "brawliprout.roster.view";
  const fold = value => value.trim().normalize("NFD").replace(/\p{M}/gu,"").replaceAll("’","'").toLowerCase();
  const cards = Array.from(grid.children, card => {
    const heading = card.querySelector(".roster-card-heading");
    return {card, category:heading.dataset.rarity,
      names:[fold(heading.dataset.alias), fold(heading.querySelector("h2").textContent)]};
  });
  const categories = [...new Set(cards.map(row=>row.category).filter(Boolean))].sort((a,b)=>a.localeCompare(b,"fr"));
  for (const label of categories) rarity.add(new Option(label,label));
  rarity.hidden = !categories.length;

  function filter() {
    const term = fold(search.value);
    let count = 0;
    for (const {card,category,names} of cards) {
      card.hidden = (rarity.value && category !== rarity.value) || !names.some(name=>name.includes(term));
      if (!card.hidden) count++;
    }
    status.textContent = count ? count+" / "+cards.length : "Aucun résultat dans cette sélection.";
  }
  function display(value) {
    grid.dataset.density = value === "detail" ? "detail" : "compact";
    for (const button of buttons) button.setAttribute("aria-pressed",button.dataset.density === grid.dataset.density);
  }
  let preference;
  try { preference = localStorage.getItem(key); } catch { /* Stockage privé désactivé. */ }
  display(preference);
  for (const button of buttons) button.addEventListener("click",()=>{
    display(button.dataset.density);
    try { localStorage.setItem(key,grid.dataset.density); } catch { /* Choix valable sur cette page. */ }
  });
  search.addEventListener("input",filter);
  rarity.addEventListener("change",filter);
  window.addEventListener("pageshow",filter);
  filter();
  tools.hidden = false;
})();
