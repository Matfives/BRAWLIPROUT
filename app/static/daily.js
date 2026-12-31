// Le fuseau reste limité aux navigations journalières du site. Aucun stockage.
(() => {
  const daily = value => value === "today" || value === "yesterday";
  const zone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "Europe/Paris";
  const midnight = Date.parse(document.currentScript.dataset.midnight);
  const current = new URL(location.href);
  const initialZone = zone();
  if (Number.isFinite(midnight) && (daily(current.searchParams.get("period")) || daily(current.searchParams.get("days")))) {
    // Réévaluer les journées civiles après minuit ou au retour de veille.
    const recheck = () => {
      if (document.hidden) return;
      if (zone() !== initialZone || (!current.searchParams.has("tz") && initialZone !== "Europe/Paris")) {
        current.searchParams.set("tz", zone());
        location.replace(current);
      } else if (Date.now() >= midnight && midnight > opened) {
        location.reload();
      }
    };
    const opened = Date.now();
    recheck();
    window.setInterval(recheck, 30000);
    window.addEventListener("pageshow", recheck);
    document.addEventListener("visibilitychange", recheck);
  }
  for (const link of document.querySelectorAll('main a[href*="period="],main a[href*="days="]')) {
    const url = new URL(link.href);
    if (url.origin !== location.origin || url.pathname === "/connexion") continue;
    if (daily(url.searchParams.get("period")) || daily(url.searchParams.get("days"))) {
      url.searchParams.set("tz", initialZone);
      link.href = url.href;
    }
  }
  for (const field of document.querySelectorAll('main select[name="period"], main select[name="days"]')) {
    if (!field.form || !field.querySelector('option[value="today"]')) continue;
    field.form.addEventListener("formdata", event => {
      if (daily(field.value)) event.formData.set("tz", zone());
    });
  }
})();
