for (const image of document.querySelectorAll(".game-icon img")) {
  const reveal = () => {
    if (image.naturalWidth) image.parentElement.classList.add("loaded");
  };
  if (image.complete) reveal();
  else image.addEventListener("load", reveal, {once: true});
}

// Conserver la place et le nom de la carte ou du brawler si le fichier local manque.
for (const image of document.querySelectorAll(".ux2 .map-thumb img, .ux2 img.brawler-portrait, .ux2 .mode-index-art img")) {
  const fallback = () => {
    const placeholder = document.createElement("span");
    if (image.classList.contains("brawler-portrait")) {
      placeholder.className = image.className + " brawler-portrait-missing";
      placeholder.setAttribute("aria-hidden","true");
    } else if (image.closest(".map-thumb")) {
      image.remove();
      return;
    } else {
      placeholder.textContent = "Visuel indisponible";
    }
    image.replaceWith(placeholder);
  };
  if (image.complete && !image.naturalWidth) fallback();
  else image.addEventListener("error", fallback, {once:true});
}
