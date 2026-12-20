# Phase 3 · Tableau de bord et accueil public

Branche `feature/ux-visual-v2` à partir de `76a7965`. Les changements concernent le tableau de bord personnel et local ainsi que l’accueil des visiteurs. La navigation partagée de la phase 2 conserve ses destinations. Les pages métier, les autorisations, les comptes, les sauvegardes et le rythme de collecte restent inchangés.

## Validation graphique

Les images proviennent des routes FastAPI rendues par Jinja. Le profil de test « Orion », son club « Orage », les dates et les performances sont fictifs. L’archive temporaire contient 90 relevés de trophées, 626 parties sur 30 jours et 80 brawlers. Les chiffres de démonstration restent dans les tests et la documentation.

| Vue | Référence | Phase 3 |
|---|---|---|
| Ordinateur | [Prototype](../captures/1280.png) · [Phase 2](../phase2/dashboard1280.png) | [Tableau de bord](captures/rich1280.png) · [Animation et interactions](captures/dashboard.webm) |
| Mobile | [Prototype](../captures/390.png) · [Phase 2](../phase2/dashboard390.png) | [Indicateurs et courbe](captures/rich390.png) · [Classé et brawlers](captures/rank390.png) · [Radar](captures/radar390.png) |
| Sections secondaires | | [Bilan, équipements et dernières parties](captures/week1280.png) |
| Historique limité | | [Compte sans profil](captures/start390.png) · [Historique vide](captures/empty1280.png) · [Relevé unique](captures/single390.png) · [Résultats partiels](captures/partial1280.png) |
| Accueil public | | [Ordinateur](captures/home1280.png) · [Mobile](captures/home390.png) |

![Tableau de bord de test à 1280 pixels](captures/rich1280.png)

La vidéo WebM montre le chargement, le tracé des SVG, les compteurs, le changement de période, le survol, le passage au Classé et le tableau des modes. Les PNG montrent les valeurs finales avec mouvement réduit. Les deux séries ont été prises à des instants distincts.

## Parcours et données

- **Identité et suivi** — l’en-tête réunit le nom, le tag, l’avatar et le club cliquable. Il distingue « Sans club » et « Club indisponible ». Le suivi, la dernière collecte réussie, les erreurs et le formulaire Actualiser restent au-dessus des indicateurs. Le contrôle du tag du profil principal reste actif. Un compte sans profil est guidé vers la recherche.
- **Quatre indicateurs** — trophées et trophées de prestige du profil, parties archivées et taux de victoire. Le niveau de prestige, la progression depuis le début du suivi, les équipements, les répartitions par classe ou rareté et les cinq dernières parties figurent plus bas.
- **Évolution des trophées** — la courbe commence sur 30 jours et accepte 7 ou 90 jours. L’axe horizontal respecte les dates réelles. Un curseur natif permet d’explorer les points à la souris, au toucher, avec les flèches, Début et Fin. Sa valeur annoncée inclut date, heure et total. Le dialogue Relevés donne le tableau des points affichés et un lien vers l’historique complet.
- **Classé** — la carte reprend le dernier rang archivé, sa traduction, son écusson, l’ELO et la date de dernière observation. L’anneau ouvert utilise les couleurs de la ligue. Sa longueur reste constante car aucun seuil de division vérifié n’est disponible. Un ELO nul est affiché et une valeur absente est signalée.
- **Brawlers** — les trois meilleurs gains positifs sur sept jours apparaissent avec leurs portraits et résultats. « Tout voir » déplie jusqu’à cinq lignes selon les données disponibles. Les liens vers les fiches sont conservés.
- **Modes** — le radar compare les taux par mode sur 7 ou 30 jours, séparément pour les Trophées et le Classé. Les axes représentent jusqu’à cinq modes avec résultats décisifs, par volume de parties. Sous trois modes exploitables, une liste prend le relais. Les libellés, points et infobulles donnent accès aux effectifs et aux pages filtrées. Le tableau Résultats contient tous les modes observés, y compris ceux dont le taux est indisponible.
- **Accueil** — recherche par tag, accès aux clubs, avantages du suivi et inscription. L’accueil d’un compte connecté garde ses favoris. Les portraits viennent du catalogue local. Les avatars et écussons passent par les résolveurs existants et leur repli textuel.
- **Animations** — apparition décalée, compteurs sur 570 ms et tracés sur 700 ms. Le retour visuel d’actualisation est limité à deux tours. Les effets tiennent compte de `prefers-reduced-motion`. Les liens vers les historiques restent accessibles sans JavaScript.

## Règles statistiques

La période principale couvre les 168 dernières heures. Le bilan affiche ses bornes en heure de Paris. Les sept jours précédents servent de comparaison pour les parties et le taux. Les mini-courbes de ces deux indicateurs utilisent sept tranches consécutives de 24 heures. Les parties sans date exploitable ne peuvent entrer dans ces fenêtres. Le journal de jeu peut être incomplet. Les récaps accessibles depuis le bilan conservent leurs semaines civiles et leurs filtres.

**Exemple de la capture** — 142 parties comprennent 71 victoires, 50 défaites, 7 égalités et 14 résultats inconnus. Les 121 résultats décisifs donnent 71 / 121, soit **58,7 %**. L’écart avec la période précédente est exprimé en points de pourcentage. Un classement en Survivant ne suffit jamais à attribuer une victoire. Les tranches non observées, les taux sans résultat décisif et les comparaisons impossibles restent indisponibles.

Pour les trophées et le prestige, l’écart utilise le premier et le dernier relevé exploitables **dans la fenêtre**. La carte ne montre l’écart que si le dernier total concorde avec celui affiché. L’historique détaillé peut prendre un point de référence antérieur à la borne. La courbe garde le premier point puis le dernier point de chaque journée parisienne observée et interrompt le tracé aux jours manquants. Les points isolés restent visibles. Avec moins de deux points, un message explique la situation. Un prestige incomplet ne devient jamais un zéro.

## Architecture et coût

Les lectures passent par une connexion SQLite en lecture seule et une transaction de consultation. Le tableau de bord lit jusqu’à 90 jours de trophées, 7 jours de prestige et le dernier relevé Classé. Une même requête sur les parties du joueur sur 30 jours alimente le bilan, les mini-courbes, les quatre combinaisons du radar et les résultats des meilleurs brawlers. Les calculs de gains réutilisent les historiques de brawlers existants. La lecture des dernières parties conserve son chemin habituel. Aucun nouveau cache persistant, appel Supercell, changement de schéma ou paquet applicatif.

| Mesure locale sur la fixture équipée | Phase 2 | Phase 3 |
|---|---:|---:|
| Médiane de réponse TestClient | 43,19 ms | 62,59 ms |
| Corps HTML en octets | 23 289 | 45 530 |
| HTML épuré et compressé en gzip, estimation | 5 236 o | 9 468 o |
| Requêtes au transport Supercell simulé pendant la mesure | 0 | 0 |

Mesure sous Windows avec la même fixture et le même environnement Python, dans une copie du commit de départ puis dans le répertoire courant. Deux passages de chauffe par version et 20 requêtes mesurées sur le profil en cache. Les valeurs gzip excluent les jetons CSRF. Les deux fichiers supplémentaires du tableau de bord représentent 31 320 octets, environ 9,5 ko en gzip. La feuille dédiée à l’accueil visiteur représente environ 1,7 ko en gzip.

**Coût observé** — 19,40 ms supplémentaires au rendu initial, soit environ 45 %. Une première mesure sans équipements dans la fixture donnait 42,87 puis 59,59 ms. Les filtres, les infobulles et les tableaux se mettent ensuite à jour dans le navigateur sans requête réseau. Le temps de lecture dépend du volume de parties et de la taille des journaux. Les mesures ne prédisent ni la latence du VPS ni le temps de peinture sur téléphone. Surveiller les profils très actifs avant d’envisager une optimisation supplémentaire.

## Vérifications

| Contrôle | Résultat |
|---|---|
| Tests ciblés | 164 réussites, dont six nouveaux tests du tableau de bord |
| Suite complète avec OpenSSL disponible | 685 réussites, aucun échec, quatre tests ignorés en 259,61 s |
| Fixtures FastAPI de capture | Quatre cas réussis, six pages générées localement |
| Edge sans interface | 320, 390, 768, 1280 et 1920 px, aucun débordement horizontal constaté |
| JavaScript | Syntaxe contrôlée avec Node, aucune erreur de console aux cinq largeurs |

Les nouveaux tests couvrent les bornes, l’isolation des tags, les égalités, les résultats inconnus et le Survivant, les trous de l’historique, le prestige incomplet, le rang sans ELO, les gains, la lecture unique des parties, l’absence d’appel supplémentaire et le retour aux gabarits historiques.

Les contrôles navigateur portent sur les six pages, le changement de période, le curseur, les dialogues, le clavier, le toucher émulé, le dépliage des cartes et les destinations filtrées. Ils vérifient le démarrage et la fin des effets, l’absence d’animation en mouvement réduit, les portraits et le dégagement du pied de page mobile. Après la suite Python, les ajustements d’alignement et d’interaction ont été validés par un nouveau passage navigateur aux cinq largeurs.

Deux contrôles de liens symboliques sont indisponibles sur ce poste et deux autres nécessitent Linux avec systemd. L’avertissement de dépréciation Starlette relatif à httpx subsiste. Les essais ne couvrent pas les appareils physiques, Safari, les lecteurs d’écran ni la disponibilité réseau réelle des images distantes.

### Reproduire les captures PNG

Depuis la racine du dépôt avec l’environnement Python de test actif, Node, Edge et `playwright-core` déjà disponible pour Node. Ces outils servent à la vérification locale. Les images du CDN sont simulées avec les fichiers de la phase 1 et les autres destinations externes sont bloquées. Les rendus intermédiaires sont écrits dans `.pytest_cache`.

```powershell
$env:PYTHONPATH = "tests"
python -m pytest -p conftest -s -q docs/ux-v2/phase3/render.py
node docs/ux-v2/phase3/browser.cjs
```

La variable facultative `UX_CAPTURES` choisit le dossier de sortie des PNG. La vidéo a été enregistrée séparément sur la page locale. Pour les tests de l’application, utiliser `python -m pytest -q tests/test_dashboard_v2.py` puis `python -m pytest -q -rs`.

## Fichiers et retour arrière

| Chemins | Rôle |
|---|---|
| `app/dashboard.py`, `app/main.py` | Agrégats et branchement du contexte V2 |
| `app/battle_archive.py`, `app/weekly_brawler_gains.py` | Partage du parcours des matchs et du calcul des gains |
| `app/templates/dashboard.html`, `app/templates/ux/dashboard.html`, `app/templates/ux/radar.html` | Tableau de bord, courbe, bilan, Classé et modes |
| `app/templates/ux/navigation.html`, `app/templates/ux/components.html` | Identité compacte et symboles SVG |
| `app/templates/profile_card.html`, `app/templates/weekly_brawler_gains.html` | Retrait des anciens blocs du pilote et adaptation des cartes |
| `app/templates/home.html`, `app/templates/ux/welcome.html` | Accueil visiteur |
| `app/static/dashboard.css`, `app/static/dashboard.js`, `app/static/welcome.css` | Styles isolés et interactions |
| `tests/test_dashboard_v2.py` | Tests de non-régression |
| `docs/ux-v2/phase3/` | Rapport, scripts de contrôle, captures et vidéo |

Le commutateur `BRAWL_UX_V2=0` au démarrage de FastAPI rétablit les gabarits historiques et évite les agrégats du nouveau tableau de bord. Pour réactiver la V2, supprimer la variable ou lui donner la valeur `1`, puis redémarrer le processus. Aucune opération de migration ou de restauration n’est requise. Aucune publication, fusion ou intervention en production n’a été effectuée.
