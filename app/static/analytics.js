/* Un seul événement par chargement ; aucune donnée de compte ou de recherche. */
(() => {
  const config = document.getElementById('brawl-analytics');
  if (!config || config.dataset.enabled !== '1' || navigator.doNotTrack === '1' || navigator.globalPrivacyControl) return;
  if (!config.dataset.domains.split(',').includes(location.hostname.toLowerCase())) return;
  try { if (localStorage.getItem('umami.disabled') === '1') return; } catch (_) { /* Stockage indisponible. */ }
  const script = document.createElement('script');
  script.src = 'https://cloud.umami.is/script.js';
  script.dataset.websiteId = config.dataset.website;
  script.dataset.autoTrack = 'false';
  script.referrerPolicy = 'no-referrer';
  script.onload = () => {
    if (!window.umami) return;
    let referrer = '';
    try {
      const previous = new URL(document.referrer);
      if (['http:', 'https:'].includes(previous.protocol)) referrer = previous.origin;
    } catch (_) { /* Accès direct. */ }
    window.umami.track({
      website: config.dataset.website,
      hostname: location.hostname,
      url: config.dataset.path,
      title: config.dataset.brand,
      referrer,
      language: navigator.language,
      screen: `${screen.width}x${screen.height}`,
    });
  };
  document.head.appendChild(script);
})();
