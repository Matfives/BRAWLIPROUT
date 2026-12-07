const accountMenu = document.querySelector(".account-menu");
if (accountMenu) {
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && accountMenu.open && accountMenu.contains(document.activeElement)) {
      accountMenu.open = false;
      accountMenu.querySelector("summary").focus();
    }
  });
  document.addEventListener("click", (event) => {
    if (accountMenu.open && !accountMenu.contains(event.target)) {
      accountMenu.open = false;
    }
  });
}
