// La navigation et les filtres restent utilisables sans script.
(() => {
  const panel = document.querySelector(".rv");
  const status = panel?.querySelector(".rv-loading");
  if (!status) return;
  const badge = panel.querySelector(".rv-medal img");
  if (badge) {
    const unavailable = () => badge.closest(".rv-medal").classList.add("rv-unavailable");
    if (badge.complete && !badge.naturalWidth) unavailable();
    else badge.addEventListener("error", unavailable, {once:true});
  }
  let timer;
  function loading() {
    timer = setTimeout(() => { status.hidden = false; }, 250);
  }
  panel.addEventListener("submit", loading);
  panel.addEventListener("click", event => {
    if (!event.defaultPrevented && !event.ctrlKey && !event.metaKey && !event.shiftKey &&
        event.target.closest("a") && !event.target.closest('a[href^="#"]')) loading();
  });
  window.addEventListener("pageshow", () => {
    clearTimeout(timer);
    status.hidden = true;
  });
})();
