# Phase 4 · Refonte des pages métier

Le travail reprend la branche `feature/ux-visual-v2` au commit `8447ff9`. Les références sont le [prototype](../index.html) et le [tableau de bord validé](../phase3/README.md). Le périmètre est local. Aucune publication, fusion ou intervention sur le VPS.

## Revue graphique

Les captures proviennent des véritables gabarits FastAPI et Jinja. Les noms, profils, historiques et appartenances sont fictifs. Les données de démonstration sont créées dans une archive temporaire par le script de vérification. La série principale comporte 80 brawlers, 638 parties, 90 relevés de trophées et un club de dix membres. Les données de production restent issues des sources habituelles.

| Écran | Ordinateur | Mobile |
|---|---|---|
| Profil principal | [1 280 px](captures/rich-profile-1280.jpg) | [390 px](captures/rich-profile-390.jpg) |
| Autre joueur | [1 280 px](captures/rich-visitor-1280.jpg) | [390 px](captures/rich-visitor-390.jpg) |
| Profil partiel | [1 280 px](captures/partial-profile-1280.jpg) | [390 px](captures/partial-profile-390.jpg) |
| Trophées | [1 280 px](captures/rich-trophies-1280.jpg) | [390 px](captures/rich-trophies-390.jpg) |
| Prestige | [1 280 px](captures/rich-prestige-1280.jpg) | [390 px](captures/rich-prestige-390.jpg) |
| Historique vide | [1 280 px](captures/empty-trophies-1280.jpg) | [390 px](captures/empty-trophies-390.jpg) |
| Classé | [1 280 px](captures/rich-ranked-1280.jpg) | [390 px](captures/rich-ranked-390.jpg) |
| Courbe ELO et relevés | [1 280 px](captures/elo-1280.jpg) | [390 px](captures/elo-390.jpg) |
| Fiche du club | [1 280 px](captures/rich-club-1280.jpg) | [390 px](captures/rich-club-390.jpg) |
| Club vide | [1 280 px](captures/empty-club-1280.jpg) | [390 px](captures/empty-club-390.jpg) |
| Galerie de brawlers | [1 280 px](captures/rich-roster-1280.jpg) | [390 px](captures/rich-roster-390.jpg) |
| Fiche de Mortis | [1 280 px](captures/rich-detail-1280.jpg) | [390 px](captures/rich-detail-390.jpg) |
| Modes | [1 280 px](captures/rich-modes-1280.jpg) | [390 px](captures/rich-modes-390.jpg) |
| Survivant | [1 280 px](captures/rich-mode-1280.jpg) | [390 px](captures/rich-mode-390.jpg) |
| Carte Skull Creek | [1 280 px](captures/rich-map-1280.jpg) | [390 px](captures/rich-map-390.jpg) |
| Bilan par carte | [1 280 px](captures/rich-maps-1280.jpg) | [390 px](captures/rich-maps-390.jpg) |
| Récap Trophées | [1 280 px](captures/rich-recap-1280.jpg) | [390 px](captures/rich-recap-390.jpg) |
| Récap Classé | [1 280 px](captures/rich-rc-1280.jpg) | [390 px](captures/rich-rc-390.jpg) |
| Récap Club | [1 280 px](captures/rich-team-1280.jpg) | [390 px](captures/rich-team-390.jpg) |
| Favoris | [1 280 px](captures/rich-favorites-1280.jpg) | [390 px](captures/rich-favorites-390.jpg) |
| Objectifs | [1 280 px](captures/rich-goals-1280.jpg) | [390 px](captures/rich-goals-390.jpg) |
| Skins | [1 280 px](captures/rich-skins-1280.jpg) | [390 px](captures/rich-skins-390.jpg) |
| Connexion | [1 280 px](captures/rich-login-1280.jpg) | [390 px](captures/rich-login-390.jpg) |
| Inscription | [1 280 px](captures/rich-register-1280.jpg) | [390 px](captures/rich-register-390.jpg) |
| Paramètres | [1 280 px](captures/rich-settings-1280.jpg) | [390 px](captures/rich-settings-390.jpg) |
| Administration | [1 280 px](captures/rich-admin-1280.jpg) | [390 px](captures/rich-admin-390.jpg) |

Les trois aperçus mobiles montrent également les commandes de téléchargement et de partage pour les bilans [Trophées](captures/png-rich-recap-390.jpg), [Classé](captures/png-rich-rc-390.jpg) et [Club](captures/png-rich-team-390.jpg).

![Fiche joueur et évolution de la semaine](captures/rich-profile-1280.jpg)

## Parcours et choix de présentation

**Profil joueur.** Le bandeau réunit l’avatar, le pseudo, le tag, le statut de consultation, le club et son emblème, le rang traduit, l’ELO et les niveaux de prestige. La fiche du profil principal affiche son suivi actif. La fiche d’un autre joueur reste en lecture seule pour ses statistiques. L’ajout aux favoris et la confirmation de remplacement restent soumis aux mécanismes existants. La section hebdomadaire reprend les quatre indicateurs du tableau de bord et les mini-courbes avec les observations disponibles. La collection, les équipements, les gains et les parties récentes complètent le profil. Les liens personnels vers les skins restent réservés au parcours personnel.

**Trophées et prestige.** Le total, la variation calculée par la page et le maximum des relevés affichés précèdent le graphique. Ce maximum inclut un éventuel point de référence et ne prétend pas être le record absolu du compte. Les sélecteurs gardent les paramètres de série et de période. Le curseur parcourt les valeurs exactes à la souris, au toucher et au clavier. Une infobulle se place sous le tracé sur petit écran. Le tableau des relevés, les cibles et les ruptures pour données incomplètes ou passages de prestige restent disponibles. Le tracé respecte les segments produits par chaque historique, y compris les règles de regroupement journalier existantes.

**Classé.** La carte réutilise l’anneau du tableau de bord, les couleurs des ligues et le véritable écusson. L’anneau reste de longueur constante, aucun seuil ELO n’a été supposé. Le bilan met en évidence les résultats décisifs et le taux. Des raccourcis donnent accès aux brawlers, modes, coéquipiers et parties. Les jauges des tableaux reprennent les taux déjà calculés. Le détail des cartes nécessite toujours un mode sélectionné.

**Clubs.** La bannière bleue identifie le club et distingue la consultation ponctuelle du suivi actif. Les variations sur 24 heures, 7 jours et 30 jours restent issues des observations. Trois barres montrent le suivi individuel, l’activité observée et les membres comparables. Les meilleurs gains présentent les avatars et pointent vers les profils. Le classement reste triable et filtrable. Les participations en Classé, l’historique des mouvements et le lien vers le récapitulatif du club restent disponibles. Les règles de comptage des participations et de confirmation des départs restent inchangées.

**Brawlers.** Les portraits utilisent les ressources locales sur des fonds contrastés. Les niveaux et les quantités d’équipements viennent du profil actuel. Les identifiants en double sont dédupliqués par le compteur existant. Une liste absente reste inconnue, une liste vide donne zéro et un comptage incomplet est marqué par une borne inférieure. La fiche synthétise jusqu’aux dix dernières parties archivées avec ce brawler, tous types confondus. Le taux repose exclusivement sur les victoires et défaites explicites. Le total de parties à trophées, l’objectif de prestige et ses deux vues historiques conservent leurs propres périmètres.

**Modes et cartes.** Les illustrations de modes et les miniatures de cartes utilisent les catalogues du dépôt. Les plans disponibles dans les fiches s’ouvrent en grand. Les sélecteurs, tris, comparaisons par brawler et regroupements Survivant restent en place. Le Survivant conserve ses classements Solo, Duo et Trio. Aucun placement n’est converti en victoire.

**Récapitulatifs.** Les trois types de bilan conservent leurs règles, leurs URL et leur générateur PNG. Les liens de navigation passent aux semaines proposées plus anciennes ou plus récentes pour le même tag et le même type. Sur mobile, un raccourci amène à la carte à partager. Les résultats, le périmètre des archives et les avertissements restent accessibles dans le bilan texte.

**Autres pages.** Les favoris disposent de cartes avec avatar. Les objectifs présentent la progression globale uniquement lorsque toutes les progressions sont disponibles. La grille de skins valorise les illustrations. Les formulaires de connexion et d’inscription, les paramètres et les indicateurs techniques de l’administration reprennent les surfaces et la hiérarchie du tableau de bord. Aucun changement de traitement des mots de passe, de formulaire de sécurité, de protection CSRF ou de permission.

## Architecture et retour arrière

- `app/static/pages.css` utilise les variables de la phase 2 et cible les pages métier V2. Le tableau de bord et l’accueil anonyme gardent leurs propres styles. Le CSS historique reste chargé.
- `app/static/insights.js` partage les primitives SVG, les mini-courbes et la gestion du curseur avec `dashboard.js`. Les courbes reposent sur le SVG produit par le serveur. Le script enrichit ce rendu, en conservant les descriptions et les tableaux. Les transitions et tracés sont finis et respectent la réduction des animations.
- `app/templates/ux/ring.html`, `overview.html` et `loadout.html` mutualisent l’anneau, les indicateurs du profil et les équipements. Les données du profil public réutilisent le parcours des matchs nécessaire aux gains, limité aux sept derniers jours. Les palettes des galeries sont décoratives et ne représentent ni une rareté ni une performance.
- `app/main.py`, `dashboard.py` et `player_collection.py` exploitent les profils et archives disponibles. Aucun nouveau service, paquet applicatif, appel Supercell, cache persistant, changement de schéma SQLite, de sauvegarde ou de fréquence de collecte.
- `BRAWL_UX_V2=0` au démarrage de FastAPI rétablit les gabarits historiques. Le retour au rendu V2 se fait au démarrage suivant avec la valeur `1` ou la variable absente. Aucun redémarrage de production n’a été effectué.

## Mesures de performance

Médianes de requêtes GET locales avec TestClient sous Windows, sur une extraction de `8447ff9` puis sur la phase 4. Même script, même environnement Python, deux requêtes de chauffe et sept mesures par route. Les archives sont générées avec une graine fixe et des dates relatives au moment de la mesure. Chaque série a produit **zéro requête supplémentaire** vers le transport Supercell simulé pendant la mesure.

| Page | Phase 3, ms | Phase 4, ms | HTML phase 3 / phase 4 en octets |
|---|---:|---:|---:|
| Profil | 48,80 | 56,88 | 20 784 / 25 957 |
| Trophées | 27,41 | 31,62 | 22 234 / 22 703 |
| Classé | 63,74 | 65,29 | 58 328 / 60 330 |
| Club | 48,86 | 50,93 | 31 787 / 34 461 |
| Galerie de 80 brawlers | 93,72 | 93,06 | 111 468 / 126 224 |
| Modes | 45,25 | 48,91 | 12 612 / 13 724 |
| Récapitulatif | 36,38 | 38,48 | 13 422 / 13 955 |
| Objectifs | 35,55 | 35,77 | 11 676 / 11 858 |

La première galerie V2 atteignait 130,21 ms. L’inclusion répétée du fichier d’équipements a été remplacée par une macro importée une fois. La ligne de la galerie utilise la mesure après optimisation. La dernière suppression d’un saut de ligne par carte a rétabli le balisage initial. Les autres lignes viennent de la première comparaison, avant cette modification limitée aux brawlers. Les durées fluctuent selon la charge locale. Les écarts de quelques millisecondes ne justifient pas de conclure à un gain garanti. Le profil et la galerie transfèrent davantage de données HTML. Les nouvelles ressources représentent environ 5,8 ko de CSS et 2,5 ko de JavaScript en estimation gzip, hors ressources héritées et images.

## Vérifications et limites

- Tests ciblés successifs, avec recoupements entre les lots. 55 réussites pour les profils et la navigation, 86 pour les historiques et le Classé, 24 pour les clubs, images et Classé, 81 pour les brawlers et les cartes. Le lot secondaire a signalé un cas de progression indisponible sur les objectifs. Les 14 tests correspondants passent après correction. Les deux nouveaux tests de `tests/test_ux_pages.py` vérifient les équipements, les liens avec le profil, le cache et le commutateur historique.
- Suite complète avec OpenSSL disponible. **687 tests réussis, quatre ignorés et aucun échec** en 307,23 s. Deux tests de liens symboliques sont indisponibles sur ce poste et deux exigent Linux avec systemd. L’avertissement de dépréciation de Starlette lié à httpx subsiste. Le contrôle de quarantaine des clubs a été exécuté avec les droits permettant la création du lien physique temporaire sous Windows.
- Après la suite complète, l’optimisation Jinja de la galerie a été vérifiée par **28 tests ciblés** et une comparaison du HTML du fragment dans quatre états d’équipement. Ces quatre rendus sont identiques. Les captures précèdent cette optimisation.
- **Edge sans interface** sur 50 pages et états à 320, 390, 768, 1 280 et 1 920 px. Les 250 passages ont réussi. Le contrôle a porté sur la largeur du document, les débordements de cartes, les titres et ancres, les commandes visibles sans nom, les erreurs JavaScript, les interactions clavier et le toucher émulé. Les tableaux techniques conservent un défilement interne si nécessaire. Les contrôles incluent le tri, la recherche de membre, les liens joueur et club, la séparation entre Classé général et détail d’un mode, les infobulles, l’ouverture des relevés et la réduction des animations.
- Les archives riches, partielles et absentes sont exercées pour les principales pages statistiques. Les formulaires et pages techniques sont vérifiés dans leurs états pertinents. Les trois PNG téléchargés à 390 et 1 280 px font 1 080 × 1 080 px et sont identiques octet par octet aux aperçus du navigateur.
- Les données et images distantes sont simulées localement. Les essais ne couvrent pas les appareils physiques, Safari, les lecteurs d’écran, la disponibilité réelle du CDN, la feuille de partage native ou la latence du VPS. Les contrôles d’accessibilité sont partiels. Aucune certification de conformité n’est revendiquée.

## Reproduire les vérifications

Depuis la racine du dépôt avec l’environnement Python de test actif. Le script de capture réutilise les fixtures de la phase 3. Le contrôle navigateur utilise Node, Edge et `playwright-core` déjà disponible dans l’environnement de validation. Ces outils ne sont pas requis par l’application.

```powershell
$env:PYTHONPATH = "tests;docs/ux-v2/phase3"
python -m pytest -p conftest -s -q docs/ux-v2/phase4/capture.py
node docs/ux-v2/phase4/browser.cjs
python -m pytest -q tests/test_ux_pages.py
python -m pytest -q -rs
```

Les pages intermédiaires et images locales sont écrites dans `.pytest_cache/screens`. La variable facultative `UX_CAPTURES` choisit le répertoire des captures JPEG. `UX_BENCH=1` active la mesure de performance de la fixture riche. Le comparatif utilise ce même script copié dans une extraction locale de la phase 3. Les jetons des formulaires sont retirés des fichiers HTML de contrôle.

## Historique local

| Commit | Étape |
|---|---|
| `a76c478` | Présentation commune, profil et mini-courbes |
| `b896df5` | Historiques interactifs et carte Classé |
| `bcdc0af` | Clubs, couverture et effectif |
| `e017fa5` | Brawlers, modes et cartes |
| `38a9927` | Récapitulatifs, pages secondaires et tests |
| `d39fbe9` | Ajustements après inspection mobile |
| `a3ec263` | Optimisation du rendu de la galerie |

Le commit documentaire qui contient ce rapport ajoute les scripts et la sélection de 55 captures. L’inventaire complet des fichiers se consulte avec `git diff --name-status 8447ff9 HEAD`.
