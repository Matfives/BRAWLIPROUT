# Brawliprout · UX & Visual Experience V2

## Phase 1 — Décision graphique

[Ouvrir la démo](index.html) en local depuis le dépôt, par double-clic dans Edge. Aucun serveur requis. Captures [ordinateur](captures/1280.png), [mobile](captures/390.png) et [Classé mobile](captures/390-classe.png).

**Proposition.** Afficher en premier la progression de la semaine, puis donner accès aux relevés qui expliquent chaque chiffre. Conserver la signature B! et l’or pour l’action et les trophées. Les personnages et le rang apportent la couleur. La navigation reste stable quand on change de statistique.

**Parcours de validation, environ deux minutes**

1. Cliquer sur le taux de victoire. Sur les 128 parties de Nova, 74 victoires et 42 défaites donnent 63,8 % sur 116 résultats décisifs. Les 4 égalités et 8 inconnus restent visibles dans le bilan.
2. Choisir 7 jours. Comparer les +484 trophées à la première carte. Parcourir la courbe au doigt ou avec les flèches, Début et Fin. Vérifier la liste dans « Relevés ». La période agit uniquement sur cette courbe.
3. Ouvrir « Détails » du rang, puis sélectionner un axe du radar avec son libellé. « Résultats » expose les cinq fractions et taux. Dans « Tout voir », trier le gain et filtrer les brawlers.
4. Appuyer sur Ctrl K ou ouvrir la loupe. Choisir Pixel, passer au Classé puis au bilan. Retrouver Nova via le club. Sur mobile, le bouton Menu reprend les accès latéraux.
5. Ouvrir l’atelier en bas de page et comparer chargement, absence de données et erreur.

Les joueurs, tags, périodes, seuils et mesures sont fictifs. L’état vit uniquement dans l’onglet jusqu’au rechargement. Les liens font défiler la page ou ouvrent des panneaux locaux. Aucune action sur un compte. La maquette ne reproduit ni la totalité des pages ni le moteur d’export.

## Audit de l’existant

Base étudiée `origin/dev` à `b12d174`. Sources de contexte utilisées — [README](../../README.md), [récapitulatifs](../recaps.md), [clubs](../clubs.md), [administration](../statistiques-admin.md), résolution [PlayerScope](../../app/player_pages.py) et [images de jeu](../../app/game_images.py). Inventaire des 54 gabarits HTML directement dans `app/templates`, de leurs composants et des scripts associés. Les observations ergonomiques ci-dessous sont une revue experte. Aucune mesure de comportement des utilisateurs.

| Écran et gabarits | Constat et conséquence | Intervention proposée |
|---|---|---|
| Accueil, recherche · home, player_search, player_lookup | Le tag et les étapes du suivi sont expliqués à l’arrivée. La recherche dépend ensuite des liens propres à chaque page. | Conserver le formulaire principal et son aide. Donner accès à la recherche depuis tout écran, avec exemple de tag et état introuvable. |
| Favoris · home, game_icon | La liste partage l’accueil avec l’onboarding. Une liste vide et un chargement en erreur ont des significations différentes. | Ligne avatar, pseudo, tag et lien explicite. Maintenir le message d’indisponibilité et isoler le retrait du lien du joueur. |
| Tableau de bord · dashboard, tracking_panel, recent_battles | Les états sans profil, local et suivi disposent d’actions différentes. L’introduction et l’actualisation prennent la première place avant le bilan. | Conserver l’accompagnement sans profil. Avec profil, dater les mesures, regrouper les actions de suivi, offrir un accès aux dernières parties. |
| Profils · profile_card, public_stats_player, player_collection | Le club est une destination, le rang un indicateur. Plusieurs gabarits reconstruisent l’identité. Le lien du récap dépend du tag. | Une identité commune, écusson séparé et club cliquable. Distinguer « Sans club » et « Information indisponible ». Conserver le retour public. |
| Trophées, prestige, objectifs · account_trophies, trophy_chart, trophy_controls, goals, goal_progress | Le SVG a déjà un titre, une description, une région défilante et des relevés. La densité oblige parfois à déplacer le graphique. Un objectif peut coexister avec des observations incomplètes. | Axe adaptatif, curseur et accès direct aux relevés. Garder les ruptures de série, les dates réelles, les objectifs et les trophées de prestige séparés. |
| Classé · ranked, ranked_cells, ranked_comparison, ranked_locations, ranked_teammates | Rang, ELO, filtres et tableaux en cascade forment une longue page. Le contexte du filtre risque de disparaître en descendant dans les détails. | Résumé avec date, rappel des filtres et retour à la ligne du mode. Préserver tri, carte, brawler, coéquipier et ordre des sections. Un rang sans seuil fiable reste textuel. |
| Clubs · clubs, clubs.js | Une même page couvre recherche, évolution, membres, activité et suivi. Raccourci personnel et suivi ont des effets différents. | Séparer consultation, ajout du raccourci et activation. Montrer période et couverture près des mesures. Lien inverse sur chaque membre. |
| Brawlers, skins · brawlers, brawler_detail, skins | Recherche, filtres, grilles et cartes de collection partagent des styles avec les formulaires du compte. Le portrait peut occuper une place excessive dans une liste étroite. | Carte visuelle en grille puis ligne compacte. Mutualiser portrait et progression en gardant rareté, équipement, statut manuel et objectifs. |
| Modes et cartes · trophy_modes, trophy_mode, trophy_maps, trophy_map_comparison, showdown_placements | Passage entre index, filtres, miniatures, tableau et historique. Les résultats Survivant sont des placements qui ne déterminent pas une victoire. | Fil de retour joueur → mode → carte, conserver paramètres et ancre. Garder l’agrandissement et les placements séparés du radar des taux. |
| Récaps · weekly, weekly_brawler_gains, weekly.js | Accents propres par type, formulaire, canevas 1080² et bilan HTML. Confusion possible entre total des entrées et dénominateur du taux. | Afficher la couverture à côté du taux, la période et le statut provisoire. Préserver le détail HTML, le lien canonique, le PNG et ses replis image. |
| Connexion, inscription, paramètres · account_form, email_code_form, account_settings, account_devices, account_deletion | Styles de filtres employés pour la saisie et styles du Classé pour les liens secondaires. Le cycle code, expiration, reprise et erreurs demande un repère stable. | Un champ avec libellé, aide et erreur associée, focus sur le résumé d’erreurs. Isoler les actions irréversibles, maintenir toutes les confirmations, sessions et protections. |
| Administration · admin, admin_accounts, admin_tracking, admin_components | Navigation secondaire déjà marquée par aria-current. Tableaux larges et pagination. La disponibilité des mesures varie selon la source. | Préserver le mode lecture seule, pagination et restrictions. Mode dense distinct, région de tableau nommée, unité, source et fenêtre de validité visibles. |
| Navigation · base, account_menu | 15 gabarits redéfinissent le bloc de navigation. Clubs et Récaps sont ajoutés en dehors du bloc. Nombre et position des actions changent avec la page. | Une liste de destinations conditionnée par le contexte, un accès stable au compte et une barre basse limitée à cinq entrées. Conserver le lien d’évitement. |

### Vérifications visuelles de l’existant

Neuf rendus locaux de test disponibles dans l’environnement, issus du sprint précédent, ont été rejoués dans Edge. Profil, Classé, détail d’un mode, membres, favoris, tableau de bord et trois types de récap. Styles et scripts locaux, requêtes externes bloquées. Ces fichiers temporaires ne sont pas livrés. Les autres parcours, notamment ceux du compte et de l’administration, ont été examinés dans le code uniquement.

| Largeur CSS | En-tête du tableau de bord | En-tête du Classé | Observations sur ces neuf rendus |
|---|---:|---:|---|
| 320 | 190 px | 151 px | Défilement interne de la courbe Classé et du détail de mode |
| 390 | 151 px | 151 px | Même défilement interne |
| 768, 1280, 1920 | 112 px | 112 px | Aucun de ces défilements constaté |

Aucun débordement horizontal du document sur les 45 combinaisons. À 320 px, réduire la hauteur occupée par le menu libère de la place pour les premières données. La barre basse proposée ajoute en contrepartie 66 px réservés au pied de la fenêtre.

### Dette CSS et priorités

Dans [style.css](../../app/static/style.css), 52 occurrences de `1px solid var(--border)`, 14 valeurs de rayon, sept seuils de largeur (350, 570, 600, 680, 850, 900, 960) et plusieurs blocs à 680. [weekly.css](../../app/static/weekly.css) ajoute son propre seuil et ses champs. Ces nombres indiquent des pistes de mutualisation. Le risque principal vient des sélecteurs transversaux. Par exemple `.roster-filters` habille aussi le compte, `.ranked-reset` atteint les paramètres et l’administration, `.refresh-button` sert de validation et de lien vers les récaps.

1. Priorité haute — stabilité du contexte joueur, couverture des résultats, focus et navigation étroite. Garder `player_url`, les macros de tri et les filtres existants.
2. Priorité intermédiaire — extraire champs, liens, cartes et états une famille à la fois. Réutiliser les couleurs sémantiques et les composants d’images actuels.
3. Après validation — enrichissement SVG. Les indicateurs et tableaux doivent rester compréhensibles quand le script ou l’image échoue.

## Direction graphique et composants

Les références guident quatre choix de lecture. La densité d’un tableau de statistiques comme Tracker.gg, la continuité d’identité d’OP.GG, la reconnaissance immédiate des modes et personnages de Brawlify et le bilan de période de Strava. Le système garde le monogramme incliné et la palette noire et dorée de Brawliprout. Aucun gabarit externe repris.

### Fondations

| Usage | Valeurs du prototype |
|---|---|
| Profondeur | Fond `#0c0e12`, navigation `#111318`, panneau `#181b22`, surélévation `#232731`, contour `#2a2e38` |
| Texte | Principal `#f6f7fa`, secondaire `#a7afc1`. Segoe UI puis police système, chiffres tabulaires. Corps 15 px, titres 26–38 et 18–23 px. |
| Action et statut | Or `#ffcd53`, hausse `#59e2a5`, baisse `#ff8692`, violet `#ba9aff` pour les modes et bleu `#70baff` pour le prestige. Ajouter signe, flèche ou texte à chaque statut. |
| Géométrie | Base de 4 px. Rayon des contrôles 10 px, panneaux 14–16 px. Marges internes 12–30 px et gouttières 8–24 px selon la largeur. Contenu plafonné à 1392 px. |
| Mouvement | Transitions 160 ms, décompte sur 570 ms uniquement à l’arrivée ou au changement de joueur, chargement limité à trois passages. Réduction des mouvements en CSS et JS. |
| Composition | Grand écran avec rail latéral, quatre indicateurs, courbe large et rang à droite. Barre basse jusqu’à 1090 px. À 930 px et moins, courbe sur la largeur et deux indicateurs par ligne. Sous 641 px, pile de panneaux et portraits en liste. |

[system.css](system.css) définit variables et primitives sous `.ux`. [dashboard.css](dashboard.css) contient la composition de cette démo et reste strictement local à sa page. [demo.js](demo.js) fournit exemples et interactions. [index.html](index.html) rassemble la structure et les symboles SVG. Pour la future intégration, préfixer les sélecteurs de composition sous un conteneur V2, charger la feuille uniquement pour les gabarits convertis et extraire des macros Jinja. Ne jamais importer directement la feuille de démonstration globale dans `base.html`.

### Contrats de composants

| Élément | Contenu et comportement | À préserver lors du passage à Jinja |
|---|---|---|
| `.primary`, `.text`, liens | Action dominante dorée, action discrète, destination avec ancre. Focus visible. | Lien pour naviguer, bouton pour agir, libellé accessible si icône seule. Garder les méthodes des formulaires. |
| `.metric`, `.delta` | Libellé, valeur, unité, comparaison signée et détail au clic. Mini-courbes illustratives masquées aux technologies d’assistance. | Donner la période de comparaison. Sans série comparable, retirer la variation et la miniature. Valeur finale rendue côté serveur. |
| `.identity`, `.entry`, `.portraits` | Carte joueur et carte club dans les panneaux profil et recherche. Portrait, parties et gain pour les brawlers. Nom lisible indépendamment de l’image. | Réutiliser game_icon, brawler_portrait et leur repli. Maintenir dimensions réservées et identifiants dans les URL, jamais du HTML fourni par un profil. |
| `.segment`, `.demo`, `.breakdown` | Boutons d’une période avec aria-pressed, badge de provenance, barre proportionnelle légendée par des nombres. | Unité lisible. Signaler les données provisoires et les égalités, gérer le cas sans dénominateur. |
| `.plot`, `.tip` | Courbe SVG, curseur natif, date et valeur via aria-valuetext. Infobulle au déplacement, au toucher et par touches. Tableau alternatif. | Conserver les vraies dates et les lacunes. Garder le tableau HTML disponible sans JS. |
| `.dial`, `.radar` | Écusson et arc avec ELO et progression native dans le détail. Radar sur cinq axes, boutons et tableau par mode. | N’afficher l’arc qu’avec des bornes confirmées. Expliquer l’échelle et le volume par mode. Les badges du jeu restent distincts des avatars. |
| `.list`, table, filtre | Recherche par nom ou tag, sans accents, tri des colonnes et annonce du sens par aria-sort. | Conserver les macros de battle_filters et table_sort, le tri numérique des absences et les filtres par URL. |
| `.rail`, `.bottom`, dialog | Une section active par ancre. Menu mobile issu du rail. Panneau nommé, fermeture dédiée et Échap. | Une source de liens et de permissions. Vérifier la restitution du focus et la position après retour navigateur. |
| `.lab`, `.example` | Sélecteur de chargement, vide et erreur, annonce de statut et nouvelle simulation. | Une erreur temporaire permet de réessayer. Réserver les alertes urgentes aux blocages. Ne jamais transformer l’absence d’observations en zéro. |

**Ressources locales.** Pictogrammes de navigation en tracés SVG intégrés. Portraits du [catalogue Supercell déjà présent](../../app/data/brawler_catalog.json) et favicon du projet. Les trois PNG de `assets/` reprennent les URL utilisées par Brawliprout pour [l’avatar](https://cdn.brawlify.com/profile-icons/regular/28000014.png), [le club](https://cdn.brawlify.com/club-badges/regular/8000000.png) et [le rang](https://cdn.brawlify.com/ranked/regular/Masters.png), avec la [licence Brawlify](assets/LICENSE). Contenu de fans indépendant soumis au [règlement Supercell](https://supercell.com/en/fan-content-policy/fr/). Avant une diffusion, revoir les conditions des ressources et conserver les mentions du projet.

## Phase 2 proposée, après accord graphique

### Navigation

| Espace | Accès envisagés | Règles |
|---|---|---|
| Mon espace | Tableau de bord, Mon profil, Mes trophées, Mon classé, Mon club, Mes récapitulatifs | Profil principal du compte. Sans tag, guider vers la sélection. Sans club confirmé, proposer la recherche. Compte, favoris, paramètres et déconnexion restent accessibles depuis le menu personnel. |
| Explorer | Joueurs, Clubs, Brawlers, Modes et cartes | Recherche publique par tag et liens déjà disponibles. Brawlers et modes s’ouvrent dans le contexte sélectionné. Réserver Rotation des cartes au jour où la source et la route existeront. |
| Détail public | Profil, trophées, Classé, club, récaps du joueur consulté | Nom et tag visibles, libellés « Ses… », retour clair à Mon espace. Aucune substitution du profil principal. |
| Mobile | Accueil, Trophées, Classé, Récaps, Menu | Menu déploie les deux espaces. Recherche dans l’en-tête. Tenir compte de la zone sûre, du clavier virtuel et du dernier contrôle de la page. |

La recherche proposée regroupe les raccourcis locaux et les formulaires existants. Pour les joueurs et clubs distants, soumission explicite du tag. Aucune suggestion nécessitant une requête Supercell à chaque frappe. Réutiliser `PlayerScope`, `player_url` et les chemins publics normalisés. Porter les paramètres applicables (tag, mode, carte, période, tri) dans l’URL, restaurer l’ancre au retour. Pour un bilan club, utiliser son propre tag. Ne jamais masquer un problème de droits par un changement implicite de joueur.

### Lots et critères de sortie

1. **Socle et pilote.** Valider contraste, lisibilité des petites valeurs, priorité des indicateurs, place de la période et accès mobiles. Produire les macros d’identité, panneau, lien, champ, badge et état. Tester un tableau de bord Jinja sur données déjà présentes. Comparer captures avant/après, HTML sans JS, appels réseau et temps de rendu.
2. **Navigation et profils.** Réunir la liste des destinations. Décliner visiteur, compte sans joueur, profil principal, profil public et espace local. Tester passage favori → profil → club → membre → Classé → récap et retour, avec deux tags différents et un club inconnu. Vérifier qu’aucun suivi n’est activé.
3. **Statistiques.** Adapter trophées, prestige, Classé puis modes, cartes et brawlers. Valider séries vides, relevé unique, saison interrompue, noms longs, inconnus, égalités et Survivant. Comparer tous les nombres, URL et tris avec les réponses antérieures. Laisser de côté les indicateurs qui exigeraient de nouvelles données.
4. **Récaps, clubs et écrans sensibles.** Vérifier téléchargement et aperçu PNG, cache indisponible, erreurs et délais de collecte. Traiter compte puis administration dans des changements distincts. Vérifier les droits, protections existantes, formulaires, navigation clavier et tableaux longs.
5. **Recette par lot.** Tests ciblés puis suite complète, cinq largeurs, zoom à 200 %, contraste forcé, VoiceOver ou NVDA et vrai téléphone iOS/Android. Mesurer poids et fluidité sur appareil modeste. Conserver l’ancien gabarit jusqu’à acceptation et prévoir le retour au gabarit précédent par lot. Chaque bascule reste soumise à validation.

## Vérifications et limites

- Le scénario [check.cjs](check.cjs) réutilise Playwright Core déjà disponible pour le projet. Depuis la racine, avec le module accessible à Node et Edge disponible, lancer `node docs/ux-v2/check.cjs`. La variable facultative `OUT` désigne un dossier existant pour les captures. Aucun outil de test n’est chargé par la page.
- Succès sous Edge sans interface aux largeurs 320, 390, 768, 1280 et 1920 px. Dimensions des panneaux, images, absence d’appel HTTP(S), erreurs console, 7/30/90 jours, clavier et toucher simulé, tableaux, rang, radar, tri, filtre, recherche, club, changement de joueur, bilan, atelier et compteurs avec et sans mouvement réduit. Les trois petites largeurs utilisent l’émulation tactile.
- `python -m pytest -q tests/test_home.py tests/test_dashboard.py tests/test_public_stats.py tests/test_weekly.py` — 62 réussites. Avertissement de dépréciation Starlette sur httpx. Suite complète non exécutée pour ce changement limité à la documentation.
- FastAPI TestClient renvoie 404 pour `/docs/ux-v2/index.html`, `/ux-v2/`, `/static/ux-v2/demo.js` et `/docs/ux-v2/assets/Masters.png`. Seul `app/static` est monté. Le Dockerfile copie le code de `app` et exclut le prototype. Ne pas configurer un hébergement public du dossier docs. Aucun changement de route, collecte, sécurité, base, sauvegarde ou dépendance.
- Limites actuelles — simulation sous Edge, sans audit complet de lecteur d’écran ni mesure sur appareil physique. Données régulières et seuils fictifs de l’anneau. Les mini-courbes servent à évaluer la composition. Ne pas déduire une performance réelle de la démo. Le JS construit ses fragments à partir de constantes locales. Toute future donnée externe devra passer par l’échappement Jinja ou textContent.
- Fichiers ajoutés dans `docs/ux-v2/` — README.md, index.html, system.css, dashboard.css, demo.js, check.cjs, assets/{28000014.png,8000000.png,Masters.png,LICENSE}, captures/{1280.png,390.png,390-classe.png}. Aucun fichier de production modifié.
