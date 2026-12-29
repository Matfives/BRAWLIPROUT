// Un seul rapport privé, sans stockage côté navigateur.
(() => {
  const root = document.querySelector(".esport.coach");
  const tabs = root.querySelectorAll(".cc-nav a");
  function display() {
    const target = document.getElementById(location.hash.slice(1));
    const panel = target?.closest(".cc-panel") || root.querySelector("#global");
    root.querySelectorAll(".cc-panel").forEach(section => section.hidden = section !== panel);
    tabs.forEach(tab => {
      if (tab.hash === "#" + panel.id) tab.setAttribute("aria-current", "page");
      else tab.removeAttribute("aria-current");
    });
    const destination = panel.id === "preuves" ? "#global" : "#" + panel.id;
    root.querySelectorAll("[data-filter]").forEach(link => link.hash = destination);
    root.querySelector(".cc-filters form").setAttribute("action", destination);
    if (target?.tagName === "DETAILS") target.open = true;
    if (target && root.contains(target)) {
      if (target === panel) window.scrollTo(0, 0);
      else target.scrollIntoView({block:"start"});
    }
  }
  window.addEventListener("hashchange", display);
  window.addEventListener("pageshow", display);
  display();
})();
