# Coach Center · Esport V1.2

## Lire la page

Depuis **Esport → Mes organisations → Roster → Coach Center**, choisis 7, 30, 90 jours ou tout l’historique disponible. Le lien apparaît aux propriétaires et administrateurs de l’organisation, y compris pour un roster archivé. Le rôle sportif de coach seul ne suffit pas. L’administration globale seule ne donne pas accès à ces analyses. Les URL directes vérifient la session, les droits et le rattachement du roster à l’organisation. Le mode privé s’applique aussi aux rosters publics. Aucun export, script Umami, appel Supercell ou lien vers une autre organisation.

Les compteurs des onglets **Trophées** et **Classé** indiquent combien de parties distinctes sont attribuées à chaque catégorie. Les résultats, le taux, la progression et les tableaux portent sur l’onglet choisi. Le bloc de couverture distingue ce périmètre de l’ensemble des journaux consultés. Un tag déclaré peut appartenir à plusieurs rosters. Une attribution demeure une observation compatible avec une équipe déclarée, sans preuve contractuelle ni certification de l’identité.

## Audit de l’archive

L’audit porte sur le code de collecte, les écritures de `app/battle_archive.py`, les fixtures du dépôt, les tests Analytics et des copies SQLite synthétiques. Aucun accès aux données du VPS. La fréquence réelle des champs manquants en production est inconnue.

- Chaque entrée du journal est conservée dans `battles.payload` sous forme de JSON complet. La perspective correspond au `player_tag` de la ligne. Les champs exploitables sont `battleTime`, `event.id/mode/map`, `battle.type/mode/teams/result/rank` et les tags et sélections des participants. Aucun identifiant universel de match n’est garanti.
- La clé primaire associe le joueur à `time:<instant UTC à six décimales>` ou à `json:<empreinte>` pour les entrées non datables. Deux événements au même instant pour le même joueur sont déjà en collision à l’ingestion. L’écriture conserve le premier. Un rapprochement ultérieur ne peut pas retrouver le second. Le test de collision reproduit cette perte sur une base temporaire.
- Les exemples historiques incluent des entrées sans identifiant d’événement, sans type de compétition, avec des équipes partielles ou une liste de joueurs sans séparation des camps. Ces éléments restent exclus quand les preuves manquent. Un nom seul ne donne pas d’identifiant de brawler fiable.
- `battle_time` indique l’heure de jeu. `archived_at` indique l’insertion initiale de l’entrée dans le stockage local, quand cette colonne existe. Aucune de ces dates ne garantit la fraîcheur du dernier appel API. Les dates affichées sont en heure de Paris, les intervalles et les jours d’activité en UTC.

## Attribution et déduplication

1. Intersection de la fenêtre glissante terminée à l’heure de consultation avec chaque intervalle de `app/esport_history.py`. L’arrivée est incluse, la sortie et les archivages sont exclus. L’instant de fin est la première borne connue. Aucune rétroactivité avant l’arrivée, même si d’anciens journaux existent. Les périodes successives d’un tag sont conservées. Les membres actuels et anciens sont distingués au moment de la consultation. Seul un membre avec tag présent en jeu est compté. Le rôle historique n’est pas reconstitué à partir du rôle actuel.
2. Les données doivent confirmer le même instant UTC dans la clé, la colonne et le JSON. La perspective du joueur doit figurer une seule fois dans les équipes. Les tags sont normalisés. Un doublon, une équipe incomplète, un profil retiré parmi les participants ou un événement non identifiable invalide la perspective.
3. Le type `ranked` doit satisfaire le filtre trophées existant. `soloRanked` et `teamRanked` restent dans le Classé. Les autres types sont exclus. Pas de calcul d’ELO collectif.
4. Signatures canoniques par instant, type exact, mode, identifiant d’événement et partition complète des tags par camp, adversaires inclus. Le tri neutralise l’ordre des équipes et des joueurs. Deux matchs simultanés disjoints restent distincts. Un participant commun à des signatures incompatibles crée une ambiguïté. Si une perspective rejetée vient d’un participant de la signature, cette signature est aussi écartée.
5. Il faut au moins deux membres du roster dans le même camp. Un membre dans le camp adverse rend l’attribution incertaine. Si deux participants du camp étudié appartenaient ensemble à un autre roster à cette date, la rencontre est ambiguë, même si ce roster est privé. Les identités des autres rosters ne sont jamais renvoyées. Une équipe adverse organisée peut jouer contre le roster, sans lui être assimilée.
6. Les désaccords entre noms de cartes renseignés, sélections identifiées, résultats connus, rangs valides ou camps observés entraînent une exclusion. Si un résultat manque, le résultat agrégé reste inconnu. Avec un seul journal complet, une équipe documentant deux membres suffit. La couverture indique combien de parties disposent de plusieurs journaux. Chaque groupe validé ne compte qu’une fois.

| Format | Règle |
|---|---|
| Modes 3 contre 3 explicitement pris en charge | Deux équipes de trois, dont au moins deux membres du même côté |
| Razzia, Brawl Ball, Hors-jeu et Élimination en 5 contre 5 | Deux équipes complètes de cinq, même règle minimale de présence |
| Survivant duo et trio | Respectivement cinq équipes de deux ou quatre équipes de trois. Résultat selon le rang via `battle_outcome` et les conventions V3.1, y compris les égalités. Rang inexploitable traité comme inconnu |
| Solo, duels, formats inconnus ou incomplets, événements non compétitifs | Exclus, même si plusieurs membres figurent dans la liste des participants |

La liste exacte des modes acceptés est dans `app/esport_matches.py`. L’ancien helper `common_candidate` ne constitue pas un validateur. Le service utilise les intervalles et `players_at`, puis compare l’ensemble des équipes.

## Indicateurs et limites de lecture

- **Observée** désigne une ligne datée lue dans un journal éligible. **Retenue** désigne une ligne rattachée à un groupe valide. **Dédupliquées** désigne les perspectives supplémentaires au-delà de la première dans chaque groupe. **Attribuées** désigne les rencontres distinctes retenues. Les lignes ambiguës et les autres exclusions sont disjointes. Leurs dénominateurs sont les observations datées lues. Le compteur de journaux ayant des entrées non datables est séparé, sans supposer que celles-ci relèvent de la période.
- Couverture des membres = tags ayant au moins une observation datée lue / tags éligibles sur la fenêtre. Corroboration = matchs à plusieurs perspectives / matchs attribués de la catégorie. Couverture des brawlers = sélections identifiées dans toutes les perspectives / participations des membres. Le nombre de matchs jamais collectés est inconnu.
- Le taux est V / (V + D). Un tiret remplace une division impossible. Les binômes, présences individuelles et brawlers sont comptés par participation, paire ou sélection. Leurs totaux ne doivent pas être additionnés comme des matchs uniques. Un brawler sans ID commun à toutes les perspectives pour ce membre reste hors de son tableau.
- Le volume des décisives est insuffisant sous 10, faible de 10 à 29, modéré de 30 à 99, bon de 100 à 299 et important dès 300. Ces seuils ne mesurent ni un niveau de jeu ni une probabilité de victoire future.
- La progression compare deux blocs chronologiques disjoints de même taille, en écartant la partie centrale si nécessaire. L’écart en points est calculé à partir de dix décisives dans chaque bloc. Les points à examiner montrent les modes sous 40 % ou au-dessus de 60 % pour au moins dix décisives. Ces seuils descriptifs ne corrigent pas les différences d’adversaires, de cartes ou de périodes.
- **Bornes** — 6 000 perspectives les plus récentes ou 12 Mio de JSON, 32 Kio par entrée. Le dernier instant est écarté en entier si sa lecture est interrompue. La page indique alors une couverture partielle, y compris pour « Tout l’historique ». Les deux catégories partagent ce budget. Une entrée individuelle trop grosse est une exclusion. La pagination présente 12 lignes de tableau par page.
- SQLite en lecture seule, transaction courte avec fusion ordonnée des parcours de clé primaire, délai de verrou de 500 ms et interruption des opérations SQL longues après environ 1,5 s. Fermeture avant décodage et agrégation. Deux calculs simultanés par processus, sans cache partagé. Les limites de 128 intervalles du roster ou de 25 000 autres intervalles éligibles provoquent un refus explicite afin de ne pas ignorer de candidats concurrents. Le contrôle des autres appartenances est global et devra être remesuré si le volume des organisations augmente.

## Mesures reproductibles

Lancer `python -m scripts.bench_esport` depuis la racine. Chaque match fictif en 3 contre 3 est archivé pour trois coéquipiers. Cinq lectures simples puis trois paires de lectures simultanées par taille. Mesures du service en millisecondes par lecture, hors rendu HTML, sur Windows et Python 3.14, pendant la suite de tests.

| Lignes SQLite | Matchs analysés | Médiane seule | Médiane à deux | Maximum à deux |
|---:|---:|---:|---:|---:|
| 90 | 30 | 5,2 | 8,0 | 10,9 |
| 1 500 | 500 | 61,4 | 103,9 | 143,0 |
| 6 000 | 2 000 | 266,1 | 478,7 | 512,5 |
| 30 000 | 2 000, lecture partielle | 267,8 | 575,0 | 629,8 |

Résultats indicatifs. Les charges concurrentes réelles, les joueurs multi-rosters et la taille des JSON diffèrent sur le VPS. Contrôler le temps de verrouillage, la mémoire et les refus 503 avant tout relèvement des plafonds.

## Suivi et capacité du collecteur

Le cycle automatique parcourt les tags distincts des profils principaux et le tag historique éventuel, hors retraits. Le collecteur partage les tâches en vol, traite les tags planifiés séquentiellement, peut exécuter quatre collectes simultanées toutes origines confondues et lance profil et journal ensemble. En présence de streaming, les départs sont espacés de 200 ms. Les suspensions et les réponses 429 ralentissent les cycles. La configuration par défaut attend 900 s après le travail du cycle. Ces réglages ne garantissent pas un quota fournisseur.

Les compteurs privés de [V1.1](esport-v1.md) dans `/admin/esport` donnent les joueurs uniques actifs, les tags planifiés et les demandes supplémentaires dédupliquées. Aucun relevé de production n’a été réalisé. Pour P tags planifiés et E tags uniques demandés hors P, le coût nominal est de 2P appels par cycle, puis 2(P + E) si les demandes étaient admises. Avec trois tags synthétiques éligibles dont un déjà planifié et deux demandes distinctes restantes, le coût théorique supplémentaire serait de quatre appels par cycle, soit environ 384 par jour à 96 cycles théoriques. **V1.2 ajoute zéro appel et n’active aucune demande.**

Politique proposée pour validation produit avant activation future

1. Recueillir le consentement, définir la durée et expirer les demandes sans activité. Dédupliquer globalement et arrêter à la dernière source de suivi valide, sous réserve des profils principaux.
2. Observer la durée des cycles, les erreurs, les 429 et les appels par origine. Réserver en priorité le trafic existant, notamment les profils principaux, la recherche, les clubs et le streaming.
3. Fixer un plafond validé par cycle et une marge de sécurité. Admettre au maximum la moitié entière des appels résiduels en tags supplémentaires. Suspendre les admissions si la marge manque, si les cycles dérivent ou si un 429 survient. Tester en simulation avant une expérimentation limitée.

## Compatibilité et suite proposée

Aucune migration, table, nouvelle tâche ou persistance d’agrégats. Les six tables, la sauvegarde, la neutralisation des accès et les règles de quarantaine V1.1 restent inchangées. Exécuter `python -m pytest -q tests/test_esport.py tests/test_esport_analytics.py`. Le job Docker vérifie la séquence V1.2 → V1.1 (dd80ce8) → V1.2 avec écritures historiques. Conserver les outils de reprise au minimum en V1.1. Voir aussi la [procédure de retour arrière](esport-v1.md).

**V1.3 proposée** — Ajouter une revue privée des cas ambigus avec des motifs non identifiants, mesurer la couverture sur des journaux autorisés et étudier une lecture par tranches temporelles pour les grandes fenêtres. Historiser les changements de rôle avant toute comparaison par poste. Évaluer une politique de consentement et de budget en simulation. Conserver les recommandations de draft et de composition hors de cette étape.
