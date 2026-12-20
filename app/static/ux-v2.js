(() => {
  const menu = document.querySelector("#ux-menu");
  const search = document.querySelector("#ux-search");
  const form = search.querySelector("form");
  const type = form.querySelector("select");
  const field = form.querySelector("input");
  const owner = document.querySelector("#ux-owner");
  const tag = owner.querySelector("input");
  const status = form.querySelector("[role=status]");
  const links = document.querySelector("#ux-links");

  function configure() {
    const brawler = type.value === "brawler";
    owner.hidden = !brawler || Boolean(form.dataset.roster);
    tag.required = !owner.hidden;
    field.name = brawler ? "q" : "tag";
    field.placeholder = brawler ? "Ex. Colt" : "#TAG";
    document.querySelector("#ux-label").textContent = brawler ? "Nom du brawler" :
      type.value === "/clubs" ? "Tag du club" : "Tag du joueur";
    status.textContent = brawler ? "Recherche dans les brawlers du joueur sélectionné." : "";
    field.value = "";
  }

  function openSearch(brawler = false) {
    if (menu.open) menu.close();
    if (brawler) type.value = "brawler";
    configure();
    if (!search.open) search.showModal();
    field.focus();
  }

  type.addEventListener("change", configure);
  form.addEventListener("submit", event => {
    const name = field.value.trim();
    const brawler = type.value === "brawler";
    const raw = brawler ? tag.value.trim() : name;
    const pattern = type.value === "/clubs" ? /^#?[a-z0-9]{2,15}$/i : /^#?[a-z0-9]+$/i;
    if (!name || ((!brawler || !owner.hidden) && !pattern.test(raw))) {
      event.preventDefault();
      status.textContent = !name ? "Saisis une recherche." : type.value === "/clubs"
        ? "Tag invalide. Utilise 2 à 15 lettres ou chiffres, avec ou sans #."
        : "Tag invalide. Utilise des lettres et des chiffres, avec ou sans #.";
      (!name || !brawler ? field : tag).focus();
      return;
    }
    field.value = name;
    form.action = brawler ? form.dataset.roster || "/joueurs/" + raw.replace("#", "").toUpperCase() + "/brawlers" : type.value;
  });

  document.querySelector(".ux-find").addEventListener("click", () => openSearch());
  document.querySelector("[data-ux-menu]").addEventListener("click", () => {
    menu.querySelector("nav").replaceChildren(...Array.from(links.children, item => item.cloneNode(true)));
    menu.showModal();
  });
  document.addEventListener("click", event => {
    if (event.target.closest("[data-find-brawler]")) {
      event.preventDefault();
      openSearch(true);
    } else if (event.target.closest("[data-close]")) {
      event.target.closest("dialog").close();
    } else if (event.target.closest("#ux-menu a")) {
      menu.close();
    }
  });
  document.addEventListener("keydown", event => {
    // Un champ type=search peut sinon consommer Échap pour effacer sa valeur.
    if (event.key === "Escape" && search.open && !event.isComposing) {
      event.preventDefault();
      search.close();
      return;
    }
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      openSearch();
    }
  });
  window.addEventListener("pageshow", () => {
    if (search.open) search.close();
    if (menu.open) menu.close();
  });
})();
