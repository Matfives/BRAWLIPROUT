# Reconstitution et interprétation

## Du journal aux séries

1. L’archive déduplique à la collecte par joueur et date UTC, ou par contenu canonique sans date. La V3 lit les lignes par date puis par clé. Elle ne modifie ni la clé ni les données brutes. Une collecte tardive peut compléter ou invalider une hypothèse au calcul suivant.
2. Chaque entrée soloRanked ou teamRanked contribue au bilan des manches. Une entrée hors Classé interrompt le regroupement. Une manche sans date exploitable, antérieure au 4 mars 2024, sans carte ou sans mode ne participe pas à une série résolue.
3. La signature exige deux équipes de trois, six tags distincts normalisés et six sélections identifiées par ID positif. La première équipe est celle du joueur. Les tuples (tag, brawler) sont triés dans chaque équipe. L’identité de la carte (nom et ID disponibles), le mode, le type, la saison estimée et les changements observés de rang, d’ELO ou de saison séparent les blocs. Les tags sont ensuite retirés du modèle de présentation. Les noms seuls restent consultables dans la vue classique.
4. Un écart supérieur à six minutes coupe le bloc. Cette borne technique limite les rapprochements à distance. Elle ne suffit jamais à valider une liaison. Dans un BO3, chaque intervalle doit être compatible avec une durée positive archivée, augmentée de 0 à 30 secondes. Une seule convention de temps (début ou fin) doit expliquer toute la série. L’[ancien exemple de journal](https://github.com/pascalaigner/brawl-stars-club-league) donne 94 secondes entre deux entrées de 84 et 79 secondes, soit 10 ou 15 secondes résiduelles. La marge de 30 secondes double le plus grand de ces deux résidus. Cette calibration exploratoire sur un format antérieur et le plafond de six minutes sont des heuristiques à vérifier. Aucune distribution récente autorisée ne permet d’affirmer un quantile. Une durée incompatible à l’intérieur d’une série rend le bloc ambigu.
5. Les relevés encadrant la date doivent appartenir à la même saison identifiée et être distants d’au plus 30 minutes, deux intervalles de collecte par défaut. L’ELO antérieur n’est proposé que si aucune autre manche classée n’a suivi ce relevé avant le début du groupe. Les tranches font 1 000 points. Une manche décisive isolée est estimée BO1 uniquement si les deux rangs connus sont Bronze à Or, les deux ELO sous 3 000 et le relevé antérieur exploitable. Ce choix volontairement restrictif évite le cas ambigu de Diamant et ne prétend pas décrire le seuil officiel. Il sous-compte les BO1. Un profil de bas rang ne suffit pas à valider une séquence de plusieurs manches. Sans relevés proches, un BO3 reste possible sur signature complète et cadence compatible.
6. V et D donnent un point à l’équipe gagnante. Une égalité reste visible et ne fait avancer aucun score. Cette convention permet une manche supplémentaire, sans présumer une limite officielle de répétitions. Un résultat inconnu invalide le bloc. Arrêt à deux points, puis reprise à zéro même avec les mêmes équipes. Si le bloc se termine sur un fragment, tous ses découpages restent en attente. Un fragment non résolu n’est pas assimilé à un nombre certain de séries.
7. Les filtres sont appliqués **après** la reconstruction. Une période qui coupe une série conserve les manches comprises entre les bornes inclusives et écarte le score de série. Les périodes glissantes sont de 7 ou 30 jours. Les jours civils suivent le mécanisme de fuseau du site. La date de départ sert au suivi quotidien d’une série complète.

| Déroulé décisif | Score | Issue |
|---|---|---|
| VV | 2–0 | Victoire |
| VDV ou DVV | 2–1 | Victoire |
| VDD ou DVD | 1–2 | Défaite |
| DD | 0–2 | Défaite |

**Confirmé** nécessiterait une relation officielle vérifiée. Aucune série ne reçoit ce statut. **Reconstitution probable** correspond au niveau de confiance élevée selon les critères ci-dessus, sans probabilité calibrée. **Non résolue** indique un manque ou une contradiction. Le journal donne le motif. Une troncature invisible qui produit une séquence compatible reste indétectable. Voir le [test de sensibilité](validation.md).

## Dénominateurs

| Indicateur | Population |
|---|---|
| Taux par manche | V / (V + D) sur les manches filtrées, groupes ambigus inclus. Les égalités et inconnus restent dans le volume. |
| Taux par série | Séries gagnées / séries résolues, BO1 et BO3. |
| Couverture | Manches de séries résolues, égalités incluses, divisées par toutes les manches filtrées. |
| Scores | Nombre de BO3 du score / nombre de BO3 résolus. |
| Conversion | BO3 gagnés après la première décision gagnée / BO3 dont la première décision est gagnée. |
| Comeback | BO3 gagnés après la première décision perdue / BO3 dont la première décision est perdue. |
| Belle | Victoires à 1–1 / BO3 passés par 1–1. |
| Suites | Longueurs maximales consécutives dans la sélection. Une issue contraire, un groupe non résolu ou une frontière de saison observée interrompt la suite. |
| Performances | Même taux que l’unité choisie, par brawler personnel, mode, couple carte-mode et jour joué (10 derniers jours actifs). |
| Rang et ELO | Dernière observation et maximum ordinal interprétable du profil. La variation soustrait le premier ELO du dernier sur la période et la saison choisies, si tous sont connus et comparables. Aucun filtre de composition ne transforme un relevé global en gain attribué à une partie. |

Un taux sans dénominateur est affiché par un tiret. Les séries résolues ne peuvent avoir qu’une issue décisive. En unité manche, les matchs nuls et inconnus sont exclus du taux et du seuil minimal. La vue par manche peut surpondérer les séries longues.

## Matchups et compositions

Un brawler adverse est compté une seule fois par rencontre, de même que chaque paire alliée distincte et chaque trio trié. Les trois duos possibles incluent les associations avec le joueur. Le détail oppose son choix à chaque adversaire, sans observation d’un duel. Le résultat est celui de son équipe. Le filtre adverse restreint aussi le détail à l’adversaire demandé.

Les valeurs brutes sont affichées. Sous 5 décisions, une ligne reste consultable par fréquence mais ne participe pas au top. De 5 à 19 le recul est limité, dès 20 le volume est qualifié de documenté. Le classement utilise Wilson avec z = 1,96, n = V + D et p = V / n. Les bornes valent (p + z²/(2n) ± z √((p(1−p) + z²/(4n))/n)) / (1 + z²/n). La borne basse décroissante ordonne les meilleurs, la borne haute croissante les plus difficiles. À égalité viennent le volume puis le libellé. Les listes opposées exigent respectivement plus et moins de 50 % et affichent au plus cinq résultats. Les détails montrent les 40 lignes les plus fréquentes ou 8 couples personnels, à affiner par les filtres.

La sélection des partenaires, les cartes, l’adversité, les différences de niveau et les dépendances entre parties empêchent toute interprétation causale. Wilson sert au tri et ne garantit pas une précision individuelle de 95 %.
