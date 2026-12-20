# Journal de validation

Les résultats ci-dessous concernent le code applicatif `3ca987b`. La vérification du dernier commit, documentation comprise, est rapportée avec son SHA dans le compte rendu de livraison.

## Python et intégration

**693 tests réussis, 4 ignorés, 0 échec, 1 avertissement en 204,44 s** sur le commit applicatif avec OpenSSL disponible. Starlette signale la dépréciation de l’usage de `httpx` avec TestClient. Aucun changement de dépendances.

| Cas ignoré | Motif |
|---|---|
| `tests/test_offsite_backup.py:173` | Création de liens symboliques indisponible sur ce poste |
| `tests/test_offsite_backup.py:267` | Montage LoadCredential de systemd |
| `tests/test_offsite_backup.py:278` | Groupes de lecture sous Linux avec systemd |
| `tests/test_offsite_recovery.py:215` | Création de liens symboliques indisponible sur ce poste |

- 93 tests ciblés sur les pages, la navigation, le tableau, les modes, les cartes, la galerie, les clubs, le Classé, les profils publics et les récapitulatifs. Premier passage sous restriction Windows avec 92 réussites et un refus de création de lien physique (WinError 5) lors de la quarantaine des clubs. Le cas a réussi hors du bac à sable sur une base temporaire.
- 22 cas réussis lors de la régénération des pages de contrôle et des tests de saison et de récapitulatifs. Les six tests de présentation de `tests/test_ux_pages.py` ont réussi après ajout des cas de 5 000 relevés, d’évolution constante, de baisse, de rupture et de changement d’heure. Ces nombres se recoupent avec la suite complète.
- Vérification du commutateur dans deux processus Python isolés avec `BRAWL_UX_V2=0` puis `1`. Les valeurs importées sont respectivement fausse et vraie. Les tests de gabarits contrôlent le retrait des ressources V2 et la réactivation. Contrôle statique de la transmission Compose. Docker introuvable sur ce poste, donc aucun démarrage en conteneur ni test du commutateur dans le conteneur.
- Les tests HTTP utilisent les fixtures temporaires et les transports simulés du projet. Les tests de comptes couvrent inscription, validation email, connexion et déconnexion, mot de passe, appareils, paramètres, suppression, remplacement du profil, favoris, objectifs et suivi. Les modules d’administration et de profils publics couvrent les restrictions de rôle, l’étanchéité des données et la conservation du profil principal. Les formulaires conservent leurs validations et protections CSRF. Aucun véritable message envoyé.

## Navigateur et rendus

Windows, Edge local et Playwright Core déjà disponible hors dépendances applicatives. Les routes de test renvoient le HTML généré par FastAPI et Jinja. Les scripts interceptent les requêtes. Les images du CDN sont simulées à partir des ressources locales, y compris les en-têtes CORS dans la matrice des pages métier. Aucun compte de production.

| Contrôle | Résultat |
|---|---|
| Prototype local | 5 largeurs de référence, 320, 390, 768, 1280 et 1920 px, réussies |
| Tableau de bord et accueil | 6 scénarios aux six largeurs, dont 1024 px. Courbes, statistiques, infobulles, radar, tableaux accessibles, dialogues et animations validés |
| Pages métier | 50 pages × 6 largeurs, 300 passages sans anomalie finale détectée, aucun débordement horizontal du document ni erreur JavaScript remontée |
| Galerie | Recherche sans accent, chaîne de test HTML, rareté, densités, persistance après rechargement, nombre de cartes et colonnes vérifiés |
| Navigation | Visiteur, compte sans joueur, joueur personnel et tiers, club vers membre, objectifs, favoris, compte et administration. Vérifications combinées des liens HTTP et des interactions sur rendus locaux |
| Clavier et tactile émulé | Ctrl + K, Meta + K, saisie invalide, Échap et retour du focus, menu réduit, rail indépendant, bas de page, Home et End, sélection tactile et tris disponibles |
| Récapitulatifs | Trophées, Classé et Club en 1080 × 1080, égalité des octets avec le canevas à 1280 et 390 px. Test complémentaire en panne CDN, neuf PNG à 1280, 390 et 320 px, comparaison décodée, copie et partage simulés |
| Images et mouvement | Erreurs simulées de vignettes et portraits, initiales et états sans ressource, réduction des animations et retour au mouvement normal |
| Mesure d’audience | Trois tests Node réussis sur le filtrage des vues, les choix de confidentialité et l’indisponibilité du script |

**Anomalies intermédiaires résolues.** Huit échecs de restitution de focus lors de la première passe des pages métier. Échap est désormais traité dans la recherche lorsque le champ contient encore une valeur. Le premier test du tableau de bord supposait au moins 90 points pour 90 observations. Le 25 octobre 2026 à Paris, deux relevés UTC à 24 heures d’intervalle tombent le même jour. Le script reconstruit désormais les dates attendues dans le fuseau parisien et compare chaque horodatage, puis le nombre de points au maximum du curseur. L’agrégation applicative reste inchangée. Les deux séries ont été rejouées avec succès.

## Sécurité et limites

- Le texte des recherches et des infobulles passe par les attributs échappés de Jinja, `textContent`, `Option` ou les API DOM. Les séries emploient `tojson`. Aucune construction de fragment par `innerHTML` ou `eval` relevée dans les scripts applicatifs. Vérification avec un nom de brawler contenant du balisage, des tags invalides et une recherche sans résultat.
- Revue des fichiers et recherche locale de noms sensibles, clés privées, jetons usuels et valeurs de formulaires sur les changements des cinq phases. Pas de correspondance sensible détectée. Captures issues de données fictives, sans métadonnées EXIF détectées. Ces vérifications ciblées ne constituent pas un audit de sécurité exhaustif.
- Les tests tactiles utilisent les largeurs 320, 390 et 768. La barre inférieure est aussi contrôlée à 1024. Les zones sûres CSS sont conservées. Les mesures ne reproduisent pas les encoches physiques ou un clavier virtuel. Aucun appareil physique, Safari, lecteur d’écran ni service réel de messagerie, de jeu ou de stockage distant n’a été testé.
- **Reste à valider** sur Linux et en CI, puis sur l’infrastructure après accord, selon la [checklist](publication.md). L’exécution locale du navigateur ne teste ni la chaîne de certificats de production ni les en-têtes CORS du CDN réel.

## Reproduction locale

À la racine avec l’environnement virtuel actif, OpenSSL disponible pour les scénarios hors site, Edge et `playwright-core` résoluble par Node. Utiliser un terminal de test sans identifiants réels et une valeur par défaut V2. Les données intermédiaires restent sous `.pytest_cache`.

```powershell
$env:PYTHONUTF8 = "1"
python -m pytest -q -rs --tb=short
$env:PYTHONPATH = "tests;docs/ux-v2/phase3"
$env:WEEKLY_PREVIEW = "1"
python -m pytest -p conftest -q -s docs/ux-v2/phase4/capture.py docs/ux-v2/phase3/render.py tests/test_ranked_history.py tests/test_weekly.py
$env:BROWSER_CHANNEL = "msedge"
$env:UX_PHASE5 = "1"
$env:UX_CAPTURES = ".pytest_cache/phase5-shots"
node docs/ux-v2/check.cjs
node docs/ux-v2/phase3/browser.cjs
node docs/ux-v2/phase4/browser.cjs
node tests/weekly-browser.cjs
node tests/test_analytics_script.cjs
```

[Protocole des benchmarks](mesures.md) · [Contrôles supplémentaires du navigateur](interactions.cjs)
