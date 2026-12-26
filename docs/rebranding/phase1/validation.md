# Contrôles de phase 1

## Tests automatisés

Windows, Python 3.14 dans le venv du dépôt, API Supercell et envois Resend simulés, comptes d’essai et bases temporaires. Aucun test sur un compte ou un serveur de production.

- Le premier passage ciblé sur bilans, Streaming, emails et statistiques administrateur a donné 88 succès et 4 refus Windows lors de la création de liens physiques dans le bac à sable. Les quatre mêmes tests de sauvegarde et restauration ont réussi hors de cette restriction, sans changement du mécanisme.
- Les huit cas supplémentaires de marque et d’email ont réussi. Ils couvrent notamment les domaines non fiables, l’absence de contact, les pages indexables, les paramètres privés, le même jeton et la même configuration sur les deux origines, ainsi que l’adresse d’envoi historique après bascule.
- Le premier passage complet a donné 748 succès, 4 exclusions et 1 échec. La vérification du portrait inconnu englobait le logo de navigation. Elle exige maintenant l’absence d’image dans le contenu principal du catalogue et conserve les contrôles du nom et du portrait neutre. Ce test a ensuite réussi isolément.
- **Suite finale complète, 749 réussites, 0 échec, 4 exclusions, 1 avertissement en 260,85 s**. Les tests de sauvegarde et de restauration utilisables sur le poste sont inclus.
- Trois tests Node de mesure d’audience réussis. Titre de marque, filtrage, opt-out, absence de données privées et résistance au blocage du script.

La suite s’exécute avec `python -m pytest -q -rs --tb=short tests` puis `node --test tests/test_analytics_script.cjs`. Un avertissement Starlette signale la dépréciation de httpx dans TestClient. Les quatre exclusions concernent les liens symboliques Windows dans les tests de sauvegarde externe et de reprise, et deux vérifications Linux propres aux permissions de groupe et au montage LoadCredential de systemd.

## Graphisme et partage

Edge sans interface, Playwright Core déjà disponible sur le poste. Les pages HTML proviennent de TestClient et les fichiers statiques de la révision locale. Les appels réseau externes ont été bloqués ou remplacés par des fixtures.

| Scénario | Résultat observé |
| --- | --- |
| 320, 390, 768, 1 024, 1 280 et 1 920 px | 20 vues × 6, soit 120 contrôles sans débordement horizontal du document ni erreur JavaScript. Titre BSTracker et image de navigation chargée |
| Bilans Trophées, Classé et club | 18 téléchargements, 1 080 × 1 080, nom attendu et PNG décodé identique au canevas. Copie, titre, texte, partage natif simulé et repli manuel vérifiés |
| Deux origines HTTPS interceptées | Même fragment fictif, lecture Bearer sur l’origine de départ sans cookie, aucune transmission du jeton aux autres ressources. Lien public de bilan sur l’hôte courant et export prêt sans image de marque |
| Scripts Streaming | Cinq scénarios navigateur réussis, avec contrôle du Studio, des événements, du réseau, des données manquantes, de la modération, du cycle de session et de la révocation |

Écrans contrôlés en six largeurs avec les gabarits UX V2. Accueil, connexion, inscription, clubs, récapitulatifs, découverte Streaming, profil, trophées, Classé, modes, brawlers, Studio, pilotage, cartes, objectifs, skins, erreur de fiche brawler 404, tableau de bord, paramètres et administration. Les captures avant/après retiennent deux parcours anonymes. Le contrôle automatique des dimensions ne remplace pas une validation visuelle humaine de tous les états.

Pour reproduire les tests navigateur depuis la racine, dans un environnement local disposant de Node, Playwright Core et Edge, définir `STUDIO_CAPTURE=1` et `WEEKLY_PREVIEW=1` dans le processus de test. Laisser `BRAWL_HOSTNAME` vide pour ces fixtures. Générer les entrées en exécutant les tests de `test_weekly.py`, `test_streaming.py`, `test_stream_engine.py` et `test_stream_multi.py`. Lancer ensuite avec Node les fichiers suivants.

- [Bilans](../../../tests/weekly-browser.cjs) et [origines et repli graphique](../../../tests/brand-browser.cjs).
- [Studio](../../streaming-v1/phase1/browser.cjs), [live](../../streaming-v1/phase2/browser.cjs), [commandes](../../streaming-v1/phase2/live_ui.cjs), [multi](../../streaming-v1/phase3/browser.cjs) et [pilotage](../../streaming-v1/phase3/live_ui.cjs). Diriger les variables `STUDIO_OUT`, `STUDIO_PHASE2_OUT` et `STUDIO_PHASE3_OUT` vers des dossiers temporaires pour préserver les captures historiques.

## OBS et limites

OBS Studio réel, copie portable isolée, module navigateur CEF 127. Deux ouvertures de scène, trois sources à 1 920 × 1 080, 1 080 × 1 920 et 680 × 235. Le serveur HTTP sur boucle locale servait le gabarit rendu et les fichiers du projet, avec statistiques, retours réseau et jetons fictifs. Une sonde de test vérifiait la présence et les limites de la signature et la transparence via le DOM. Les trois sources ont atteint les relevés 3 puis 9. Animation observée, reprise après interruption, disparition du contenu après refus simulé. Ni diffusion en direct, ni essai avec un lien existant de production.

Aucun test Docker ou Linux, TLS public, DNS, envoi réel, routage historique du proxy, sauvegarde OVH réelle, partage natif sur téléphone physique ou exploration par un moteur. Docker indisponible sur ce poste. Confirmer l’ensemble du routage et les validations de plateforme avant bascule. Aucun test d’intégration de production ne découle des tests locaux sur origines simulées.
