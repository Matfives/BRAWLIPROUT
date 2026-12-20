for (const image of document.querySelectorAll(".game-icon img")) {
  const reveal = () => {
    if (image.naturalWidth) image.parentElement.classList.add("loaded");
  };
  if (image.complete) reveal();
  else image.addEventListener("load", reveal, {once: true});
}
