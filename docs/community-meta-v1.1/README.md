# Community Meta V1.1 · Quel brawler jouer sur cette carte ?

Les cartes en cours ouvrent le classement communautaire, sa justification et la comparaison avec le profil principal. Les jeux d’essai, les cartes en rotation et les statistiques des captures sont fictifs. Aucun résultat de production n’est présenté ici.

[Proposition visuelle initiale](proposition.md) · [Méthode V1](../community-meta-v1/README.md) · [Calcul du score](../../app/meta_score.py) · [Agrégation](../../app/community_meta.py)

| Parcours | Ordinateur | Téléphone |
| --- | --- | --- |
| Community Meta, rotations actuelles | [1 440 px](stats-1440.png) | [390 px](stats-390.png) |
| Map Center, mêmes choix sur 7 jours | [1 440 px](center-1440.png) | [390 px](center-390.png) |
| Analyse de Hard Rock Mine | [1 440 px](detail-1440.png) | [390 px](detail-390.png) |
| Repli de Backyard Bowl sur Brawl Ball | [1 440 px](fallback-1440.png) | [390 px](fallback-390.png) |
| Comparaison personnelle et résultats | [1 440 px](personal-1440.png) | [390 px](personal-390.png) |

**Exemple de lecture.** Sur Hard Rock Mine, Jessie arrive en tête avec 55,1/100. Ses 192 décisions donnent 69,5 % de victoires pondérées et 163,4 parties effectives. La correction ramène sa composante de performance à 62,0 %. Sa part des sélections pondérées atteint 38,8 %. Le calcul utilise les valeurs avant arrondi. Le joueur de démonstration a gagné 13 fois sur 16 avec elle, contre 134 sur 192 pour l’ensemble des profils suivis. Les deux taux comparés sont bruts.

## Audit de départ

- Base `origin/dev` à `0812658`. [L’archive](../../app/battle_archive.py) conserve le JSON de chaque combat dans `battles.payload`, par joueur et clé de partie. La [V1](../community-meta-v1/README.md) identifiait déjà les combats communs, puis ordonnait les choix d’après la borne basse de Wilson brute.
- Les sept entrées du [journal de test](../../tests/fixtures/battlelog.json) n’ont aucun compteur de trophées de brawler. Ce fichier réduit ne permet d’estimer ni le volume éligible ni la couverture réelle. Les 17 000 parties évoquées sont un ordre de grandeur. Les données du VPS et les sauvegardes n’ont pas été consultées.
- La seule source admise pour le poids est `battle.teams[][].brawler.trophies` ou `battle.players[].brawler.trophies` **dans l’entrée du propriétaire du journal**, après identification par tag. Le [modèle BattleBrawler de BrawlStats](https://brawlstats.readthedocs.io/en/latest/api.html#battlebrawler) documente ce champ entier. C’est une documentation cliente. Elle ne garantit ni sa présence dans toutes les versions du journal, ni l’instant exact par rapport au gain ou à la perte de trophées, ni le caractère cumulatif du compteur. Aucune requête à l’API du jeu pour cette vérification.
- Les [notes de Supercell](https://supercell.com/brawlstars/en/blog/release-notes/release-notes-february-2026/) et [l’aide sur le Prestige](https://support.supercell.com/brawl-stars/en/articles/prestige.html) décrivent des paliers de 1 000 trophées et une progression de Prestige. Le poids ci-dessous est une hypothèse BSTracker. Un compteur de palier réinitialisé peut sous-estimer l’expérience cumulée. Le niveau de matchmaking n’est pas observé.
- [Les relevés du profil](../../app/account_prestige_trophies.py) suivent une autre temporalité. Aucun recours au profil actuel, aux relevés proches, à `trophyChange`, au MVP, au meilleur total ou à `prestigeLevel`. Le libellé du filtre parle du nombre de trophées du brawler pour éviter d’affirmer un Prestige individuel non vérifiable.

## Périmètre et déduplication

Fenêtres glissantes inclusives de 24 h, 7 jours par défaut et 30 jours en UTC, arrêtées à l’instant du calcul. Les résultats suivent les règles BSTracker de [classification](../../app/battle_types.py) et de [placement](../../app/battle_stats.py). Duels, Classé compétitif, amicaux, modes non reconnus et Survivant sans format identifiable sont exclus. Solo, duo et trio restent distincts. L’identifiant de carte est prioritaire. À défaut, le nom sans distinction de casse forme une clé séparée. Les entrées sans carte nommée sont exclues.

Une **partie** est identifiée par l’horodatage précis et la liste triée des tags normalisés des 2 à 12 participants. Les équipes peuvent être inversées. Des groupes disjoints à la même seconde restent distincts. Les listes qui se chevauchent à cet instant, une source répétée dans un groupe ou une contradiction de mode ou de carte entraînent son exclusion. Un participant retiré exclut la partie. Il n’existe ici aucun identifiant universel qui permettrait de corriger un horodatage divergent.

Une **sélection** correspond à un propriétaire de journal et un combat validé avec un unique brawler identifiable. Les autres participants ne fournissent des sélections que s’ils ont leur propre journal. Deux profils jouant le même brawler dans une partie donnent deux sélections, une seule partie et une seule contribution groupée à l’effectif. Les volumes des brawlers et des tranches ne sont donc pas additifs.

## Trophées, compteurs et dénominateurs

| Trophées au journal | Poids par sélection |
| --- | ---: |
| 0 à 999 | 0,50 |
| 1 000 à 1 999 | 1,00 |
| 2 000 à 2 999 | 1,50 |
| 3 000 à 3 999 | 1,75 |
| 4 000 et plus | 2,00 à 4 000, puis +0,25 par tranche complète de 1 000 |

Seules les valeurs entières entre 0 et la borne technique des entiers signés SQLite sur 64 bits sont admises. Zéro est documenté comme une valeur connue. Une absence, une chaîne, un booléen, un flottant ou une valeur hors domaine restent inconnus, sans imputation. En vue toutes tranches, ces choix contribuent aux chiffres bruts et à la mesure de couverture. Ils ne reçoivent aucun poids. Une tranche explicite les écarte aussi des chiffres bruts car leur appartenance est indéterminée. Le dernier filtre regroupe les valeurs dès 4 000, sans plafonner le coefficient.

Les dénominateurs sont calculés dans la période, le mode, la carte et la tranche retenus. Le filtre brawler masque les autres lignes en conservant les dénominateurs d’utilisation et le volume du contexte. Il supprime le numéro de rang sur le portrait.

| Mesure | Définition |
| --- | --- |
| Parties | Combats distincts avec au moins une sélection dans le contexte. Dans une ligne, seuls les combats de ce brawler comptent. |
| Victoires brutes | V / (V + D) des sélections du brawler. Les décisions regroupent victoires et défaites. |
| Victoires pondérées p | Somme des poids des victoires / somme des poids des décisions connues du brawler. |
| Utilisation brute | Sélections du brawler / sélections de tous les brawlers. |
| Utilisation pondérée u | Somme des poids du brawler / somme des poids de tous les brawlers. Les égalités et résultats inconnus contribuent aux deux taux d’utilisation. |
| Écart personnel | Taux brut du profil principal moins taux brut de la communauté, en points, sur le même périmètre. La communauté inclut ce profil. |

Les ratios sont exprimés en pourcentages dans l’interface. Aucun dénominateur nul ne produit un taux. Les effectifs affichés restent des nombres de sélections ou de parties. Deux choix de poids 0,50 et 1,50 représentent deux choix, mais leurs parts pondérées valent respectivement 25 % et 75 %.

## Meta Score et niveau de fiabilité

Pour chaque partie g et un brawler, Wg est la somme des poids des sélections décisives avec compteur dans ce même combat. Avec p et u en fractions, on calcule une taille effective de Kish sur ces groupes, puis une borne basse de Wilson L.

```text
n_eff = (Σ Wg)² / Σ Wg²
z = 1,96
c = z² / n_eff
L = (p + c/2 − z × √((p(1 − p) + c/4) / n_eff)) / (1 + c)
Meta Score = 100 × (0,70 × L + 0,30 × u)
```

L’effectif ne dépasse jamais le nombre de parties avec décision pondérable. Pour deux parties de poids total 2 et 1, il vaut 9/5, même si plusieurs profils partagent le premier match. Avec un seul choix par partie et des poids constants, on retrouve Wilson V1. Multiplier tous les poids par une constante laisse p, u et l’effectif inchangés. Chaque sélection reçoit un seul poids. Aucune prime de Prestige supplémentaire n’est appliquée au score.

**Interprétation.** En supposant les parties indépendantes et une variance commune p(1 − p), une corrélation maximale au sein de chaque combat donnerait une variance de moyenne pondérée p(1 − p) × Σ Wg² / (Σ Wg)². Cette approximation pénalise les matchs partagés, y compris les opposants dont les résultats peuvent être inverses. Elle ne modélise pas toutes les dépendances entre parties. L’[extension de Wilson aux échantillons complexes](https://www150.statcan.gc.ca/n1/pub/12-001-x/2017002/article/54872/02-eng.htm) éclaire l’usage d’un effectif adapté. Ici L sert au classement, sans garantie de couverture à 95 % ni interprétation causale. Le score reste sur 100 et ne prédit pas la probabilité de victoire.

**Conditions cumulatives choisies pour cette version**

- Au moins 70 % de sélections avec compteur dans le contexte et 70 % de décisions avec compteur pour le brawler. La première condition protège la part d’utilisation, la seconde protège le taux de victoire. Ces contrôles s’appliquent après filtrage. Dans une tranche explicite la couverture est donc conditionnelle.
- Au moins 30 parties effectives et 5 profils avec une décision pondérable. Aucun profil ne peut représenter plus de 40 % du poids décisif du brawler. Cette règle limite la dépendance à un seul joueur tout en acceptant de petits groupes.
- Fiabilité modérée à ces seuils, élevée à partir de 100 parties effectives et 10 profils. Ces choix de produit restent à calibrer. Le détail expose les effectifs et le tableau indique la première cause de refus. À défaut de score, les taux disponibles restent consultables.
- Tri décroissant du score avant arrondi, puis volume, nom et identifiant. Le podium présente jusqu’à trois brawlers admissibles. Un classement relatif peut inclure un taux inférieur à 50 %. Le conseil individuel applique des exigences supplémentaires.

## Choix de la carte et personnalisation

1. Lecture locale du dernier JSON du Map Center, récent de moins de 15 minutes et sans erreur. Seules les cartes actives des modes couverts reçoivent un classement. Les deux vues partagent les mêmes plans, pictogrammes, horaires, compteurs, portraits et composant de recommandations. Les listes expirées sont masquées côté navigateur. Un rechargement permet de récupérer de nouvelles rotations.
2. Priorité au couple mode et carte. Si zéro candidat franchit les seuils dans la sélection, le mode entier est essayé avec les autres filtres inchangés, carte incluse. Le repli est étiqueté et indique les deux volumes. Un ou deux résultats locaux restent seuls. En l’absence de résultat fiable dans le mode, le podium disparaît. Le tableau reste celui de la carte.
3. La session du profil principal ouvre une comparaison privée. Le conseil requiert un score disponible, au moins 10 décisions personnelles et deux taux strictement supérieurs à 50 % (personnel brut et communautaire pondéré). Les trois meilleurs sont triés sur la somme du score divisé par 100 et de la borne de Wilson personnelle brute. Aucun tag fourni dans l’URL ne donne accès à ces données. Le Map Center conserve le classement commun.
4. Le lien vers les statistiques personnelles reprend la carte ou le mode de repli quand le profil a des résultats, avec les périodes 7 et 30 jours prises en charge. La vue personnelle ne dispose ni du filtre par tranche ni de la fenêtre glissante de 24 h. Le lien indique les élargissements à toutes les tranches ou à tout le suivi. L’historique personnel utilise le nom de carte et peut regrouper des identifiants distincts.

## Comparaisons synthétiques

Les cinq scénarios déterministes de [qualification.py](qualification.py) comportent une sélection par partie. La colonne V1 reproduit le tri Wilson brut multiplié par 100 après les seuils V1. La colonne V1.1 indique le Meta Score. Les valeurs des deux colonnes n’ont pas la même interprétation.

| Scénario | V1 | V1.1 à 70/30 |
| --- | --- | --- |
| Résultats opposés selon les trophées | Shelly 53,58 · Colt 51,89 · Bull 50,20 | Colt 52,50 · Bull 44,52 · Shelly 35,02 |
| Popularité, poids uniformes | Shelly 58,33 · Colt 51,07 · Bull 50,20 | Colt 52,89 · Shelly 45,12 · Bull 43,71 |
| Seulement 40 décisions sur 100 documentées pour Shelly | Shelly 73,33 · Colt 55,25 · Bull 44,26 | Colt 51,18 · Bull 43,49 |
| Un profil concentre 82 % du poids de Shelly | Shelly 79,02 · Colt 57,31 · Bull 48,21 | Colt 50,11 · Bull 43,74 |
| 8, 15 et 16 parties, dont un 8/8 | Aucun | Aucun |

**Sensibilité aux trophées.** Dans le premier scénario, Shelly gagne 65/80 à 500 trophées et 10/40 à 3 000. Colt gagne 40/80 et 33/40. Avec des poids uniformes à 70/30, Shelly devance Colt de 48,09 à 46,91. À mi-chemin entre poids uniforme et barème proposé, soit (1 + poids) / 2, Colt passe devant avec 49,83 contre 41,98. Avec les coefficients proposés, ses victoires à haut compteur le placent nettement en tête. L’inversion est sensible à la composition des tranches.

**Sensibilité à la popularité.** Dans le deuxième scénario, les bilans sont 36/50 pour Shelly, 116/200 pour Colt et 60/100 pour Bull.

| Performance / utilisation | Colt | Shelly | Bull |
| --- | ---: | ---: | ---: |
| 60/40 | 53,50 | 40,72 | 41,55 |
| 70/30 | 52,89 | 45,12 | 43,71 |
| 80/20 | 52,29 | 49,52 | 45,87 |

Colt reste premier. Les deux autres s’inversent entre 60/40 et 70/30. La part d’utilisation peut favoriser un brawler très joué, même si sa performance corrigée est inférieure. Lorsque beaucoup de brawlers se partagent les sélections, cette part est mécaniquement plus faible. **70/30 reste une hypothèse** pour conserver la priorité donnée à la performance. Ces essais ne démontrent aucun optimum. Une validation ultérieure nécessiterait de comparer les choix à des fenêtres postérieures, par carte et par tranche, sans utiliser le futur pour les calculer.

## Coût et compatibilité

- Même option `BRAWL_COMMUNITY_META_ENABLED`, valeur par défaut 0. Quand elle est inactive, la page répond 404 et le Map Center ne lit pas le classement. Quand elle est active, le rendu lit les fichiers locaux. Les tests interceptent les appels et vérifient l’absence de nouvelle requête à Supercell.
- Lecture SQLite en mode `ro` sur les 30 derniers jours. L’index existant `battles_played_at` permet une recherche par date et rowid, lots de 512, sans OFFSET ni tri temporaire. Les anciennes archives sans index utilisent une seule lecture ordonnée. Les lots ne forment pas une transaction unique, donc une suppression concurrente peut apparaître partiellement jusqu’au calcul suivant.
- L’agrégation en mémoire sépare les intervalles de temps disjoints. Un combat alimente le total et chacune des tranches qu’il contient, une fois par tranche concernée. Les rapports et replis par mode sont réutilisés à l’intérieur de la requête. Le cache partagé par les deux routes vit 10 minutes par processus. Un verrou évite deux constructions simultanées. Les vues restent privées avec `no-store`. Un changement de fichier ou de liste de retraits invalide le cache selon la clé V1. Pour une restauration en place, redémarrer l’application afin de vider immédiatement les agrégats.
- Aucun changement de schéma, de volume, de collecteur ni d’outil de sauvegarde. La base d’historique des rotations n’est pas requise ou interrogée. Sans JSON récent, les résultats historiques demeurent accessibles. Une erreur de lecture de l’archive laisse le Map Center disponible. Revenir à la version précédente ne requiert aucune conversion des deux bases.

### Mesures locales

Exécution Windows, Python 3.14.7. Graine 420, 100 profils, 8 cartes, 24 brawlers, quatre rotations actives, environ 8 % de compteurs manquants. Les parties ont six participants, un seul journal et des horodatages distincts. JSON synthétique réduit. Construction de l’instantané mesurée une fois par volume, préparation exclue. Pages authentifiées à chaud, médianes de 15 requêtes TestClient par route, hors réseau et rendu du navigateur.

| Parties | Instantané à froid | Community Meta 30 j | Fiche 7 j | Map Center 7 j |
| ---: | ---: | ---: | ---: | ---: |
| 17 000 | 0,600 s | 22,19 ms | 15,24 ms | 12,74 ms |
| 50 000 | 1,840 s | 25,60 ms | 16,67 ms | 16,75 ms |
| 100 000 | 4,495 s | 32,35 ms | 18,18 ms | 16,38 ms |

La première requête, y compris celle du Map Center, et les lectures simultanées peuvent attendre le recalcul. Les performances dépendent de la taille des JSON, du processeur, du stockage et de la diversité des groupes. Les compteurs par profil et par tranche augmentent la mémoire selon le nombre de combinaisons observées et de processus. Les mesures ne caractérisent ni les pointes de trafic ni la mémoire maximale du VPS.

## Limites d’interprétation

La population des profils suivis est sélectionnée. L’activité, la complétude du suivi, les coéquipiers, les compositions récurrentes, les adversaires, le niveau de jeu et les équilibrages influencent les taux. Le seuil de 40 % ne neutralise ni plusieurs profils très actifs ni leur influence sur l’utilisation. Des trophées manquants non aléatoirement peuvent biaiser la pondération malgré la couverture minimale. Une carte peu jouée peut rester sans conseil, notamment après filtrage. Le mode de repli agrège des cartes au terrain différent. Le classement ne tient pas compte des brawlers débloqués ou disponibles pour une composition spécifique. Il décrit la communauté BSTracker, sans extrapolation mondiale.

## Reproduire les contrôles

Depuis la racine, avec les dépendances de test du projet, Node, Playwright et Chromium installés. Pour Edge, définir `META_BROWSER=msedge`. Les fichiers temporaires sous `.pytest_cache` restent locaux. Les captures n’utilisent aucun service externe.

```sh
python -m pytest -q tests/test_community_meta.py tests/test_meta_score.py tests/test_map_center.py
python -m pytest -q tests -rs
node --check app/static/map-center.js
node --test tests/test_insights.cjs tests/test_analytics_script.cjs
export META_OUT=.pytest_cache/meta11
PYTHONPATH=tests python -m pytest -p conftest docs/community-meta-v1.1/qualification.py -s -q
node docs/community-meta-v1.1/browser.cjs
```

La recette V1.1 couvre les trois charges, la génération des vues et cinq comparaisons de classement. Le contrôle navigateur parcourt six vues sur sept largeurs de 320 à 1 920 px, vérifie les débordements horizontaux, les filtres, les deux accès à la fiche, le plan, le tri et l’expiration de la liste. Les tests automatisés couvrent aussi les anciennes archives, les seuils, les tranches, les placements, les miroirs, le cache, l’absence de données, la confidentialité et les erreurs SQLite.
