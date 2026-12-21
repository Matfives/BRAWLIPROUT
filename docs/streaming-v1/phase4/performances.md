# Mesures locales et scénarios reproductibles

Environnement Windows, Python 3.14, SQLite temporaire et Supercell simulé. Les durées de calcul, les délais virtuels et le temps de service sous charge répondent à des questions différentes. Aucun débit OVH ou plafond fournisseur ne peut être déduit de ces essais.

## Horloge accélérée

[simulation.py](simulation.py) exécute quinze réservations de groupes indépendantes. Les sessions commencent à la même seconde pour 2, 4 ou 8 heures. Le moteur utilise son arbitre, son calcul de statistiques, la réservation, le contrôle d’échéance et le client HTTP sur transport fictif. La latence injectée par paire suit le cycle 250, 400, 600 et 1 250 ms. Le profil et le journal du premier joueur renvoient 429 au relevé 15 avec 90 s de suspension. Le journal seul répond 503 au relevé 30 de chaque tag. Les demandes manuelles et la consultation récente du premier profil se répètent toutes les dix minutes. Trois autres tags sont traités toutes les 900 s.

Chaque nombre d’appels provient du compteur par origine, rapproché du nombre de requêtes HTTP interceptées. Une paire représente deux requêtes. Le retard est mesuré au départ planifié, par rapport à la plus ancienne échéance due, en secondes. Les lectures des sources sont mesurées dans une passe distincte.

| Lives | h | Streaming | Manuel | Normal | Lectures des sources | Paires par tag en live | Retard médian / p95 / max (s) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 2 | 236 | 2 | 48 | 2880 | 119–119 | 0,0 / 0,0 / 32,1 |
| 1 | 4 | 472 | 2 | 96 | 5760 | 237–237 | 0,0 / 0,0 / 32,1 |
| 1 | 8 | 948 | 2 | 192 | 11520 | 475–475 | 0,0 / 0,0 / 32,1 |
| 5 | 2 | 1180 | 2 | 48 | 14400 | 118–119 | 0,0 / 0,305 / 91,2 |
| 5 | 4 | 2360 | 2 | 96 | 28800 | 236–237 | 0,0 / 0,05 / 91,2 |
| 5 | 8 | 4740 | 2 | 192 | 57600 | 474–475 | 0,0 / 0,0 / 91,2 |
| 10 | 2 | 2348 | 2 | 48 | 28800 | 117–118 | 0,0 / 0,75 / 91,3 |
| 10 | 4 | 4720 | 2 | 96 | 57600 | 236–237 | 0,0 / 0,75 / 91,3 |
| 10 | 8 | 9472 | 2 | 192 | 115200 | 473–474 | 0,0 / 0,75 / 91,3 |
| 25 | 2 | 5868 | 2 | 48 | 72000 | 117–118 | 0,0 / 0,617 / 91,2 |
| 25 | 4 | 11800 | 2 | 96 | 144000 | 236–237 | 0,0 / 0,4 / 91,2 |
| 25 | 8 | 23676 | 2 | 192 | 288000 | 473–474 | 0,0 / 0,35 / 91,2 |
| 50 | 2 | 11682 | 2 | 48 | 144000 | 116–117 | 0,05 / 0,75 / 91,3 |
| 50 | 4 | 23510 | 2 | 96 | 288000 | 235–236 | 0,05 / 0,75 / 91,3 |
| 50 | 8 | 47166 | 2 | 192 | 576000 | 471–472 | 0,05 / 0,75 / 91,3 |

Les consultations récentes ajoutent zéro appel. Une première demande manuelle lance une paire, les suivantes réutilisent les résultats disponibles. Les trois profils normaux ont reçu tous leurs cycles, y compris les reprises après suspension. Aucun écart supérieur à un relevé entre streamers dans un même essai. À 50, une vague initiale exige déjà au moins 49 secondes d’espacement. Une pause partagée peut dépasser 90 secondes de retard. La faible dispersion des moyennes ne garantit donc pas la fraîcheur d’un relevé individuel.

Cette passe séquence les paires et avance l’horloge à la réception du profil. SQLite est en mémoire, l’écriture des archives hors Streaming est simulée et les droits restent fixes entre le début et la clôture. L’ordonnanceur vérifie les expirations et l’absence de tâche en vol à la fin. L’épuisement du quota de huit heures est contrôlé. Les changements de droits, arrêts, redémarrages et réinitialisations sont exercés séparément dans les tests de régression.

[readers.py](readers.py) appelle directement le gestionnaire de lecture avec deux sources par streamer toutes les cinq secondes, réparties sur trois IP fictives. Les colonnes de lectures à 2 h et 4 h sont des points de passage du même essai de 8 h par effectif. Au total **1 048 320 lectures** réussies, SQLite en mémoire en lecture seule, sans requête Supercell. Les configurations sont fixes, les sessions de test ont été préparées sur un instantané de 50 comptes. Ce contrôle inclut l’autorisation et la sérialisation, sans réseau, sans middleware HTTP ni coût d’ouverture de fichier. Il ne mesure pas un débit de production.

## Charge en temps réel

[disk.py](disk.py) utilise FastAPI via ASGI, dix démarrages concurrents, deux lecteurs par live, seize vagues synchronisées à cinq secondes d’intervalle sur 75 s, deux vagues de trois profils ordinaires et une modification d’objectif et de style. Le deuxième passage des profils normaux est volontairement anticipé pour provoquer une concurrence, sans modifier la configuration à 900 s. La latence HTTP externe est simulée à 150 ms. Les écritures et les lectures SQLite sur disque sont réelles. Des tests Python s’exécutaient en parallèle sur ce poste.

| Mesure locale | Médiane | p95 | Maximum |
|---|---:|---:|---:|
| Lecture ASGI de l’overlay | 358 ms | 462 ms | 543 ms |
| Collecte avec archivage | 234 ms | 614 ms | 834 ms |
| Retard du départ planifié | 0,83 s | 8,73 s | 9,66 s |
| Durée de BEGIN IMMEDIATE | 0,88 ms | 1,72 ms | 65,46 ms |

- 331 réponses Brawliprout réussies dont 320 lectures. 52 requêtes Supercell fictives dont 40 Streaming et 12 normales. Aucun appel manuel ou provoqué par OBS.
- 26 collectes complètes. Aucune erreur de verrouillage observée. La durée d’entrée en transaction inclut le coût SQL et l’attente du verrou, sans instrumenter toute l’attente interne de SQLite.
- Croissance du fichier de 32 Kio. Journaux de jeu vides, donc aucune extrapolation du stockage d’une saison.
- Pic de 1 247 401 octets d’allocations Python tracées, 287 615 octets encore tracés en fin d’exercice. Ce compteur exclut notamment les allocations natives et ne représente pas la mémoire résidente totale.
- Jusqu’à 50 tâches asyncio échantillonnées, clients et middleware inclus. Après fermeture il reste uniquement la coroutine de test. L’essai couvre deux passages par streamer, insuffisants pour exclure une fuite lente.

## Historique SQLite

Un seul tag, 2 000 bilans clôturés et une session active, 240 parties dans les huit dernières heures. Vingt-cinq mesures par opération, valeurs médiane / p95 en millisecondes. Les statistiques mesurent la sélection et les trois agrégations. Le tableau de supervision mesure la lecture serveur, sans rendu HTML. Les temps d’historique incluent ouverture et décodage JSON.

| Parties | Bilan | Quota | Supervision | Tout l’historique | Page de 25 |
|---:|---:|---:|---:|---:|---:|
| 10 000 | 4,58 / 5,02 | 14,70 / 16,46 | 5,74 / 6,83 | 113,57 / 143,64 | 7,69 / 10,22 |
| 50 000 | 4,50 / 5,35 | 14,29 / 16,94 | 5,59 / 6,96 | 115,92 / 143,98 | 7,71 / 9,51 |
| 100 000 | 5,09 / 5,99 | 17,73 / 22,50 | 6,58 / 8,71 | 115,70 / 163,61 | 7,61 / 9,14 |

Le premier passage à 100 000 parties a mesuré 92,56 ms contre 6,90 ms pour les 25 plus récentes. Le changement de pagination réduit ensuite la réponse HTTP initiale de 1 651 888 à 20 861 octets **(−98,7 %)**. Le bouton de chargement poursuit la lecture avant le dernier identifiant reçu. L’appartenance au compte est vérifiée à chaque page. Les rafraîchissements périodiques gardent une seule ligne.

`EXPLAIN QUERY PLAN` confirme l’utilisation de la clé primaire de `battles` sur le tag et la plage de dates, de `stream_history` pour le compte, de `stream_tag_time` pour le tag et de `stream_quota_end` pour les intervalles récents. Le filtre temporel par compte parcourt encore les lignes du compte. Surveiller ce coût avec des historiques plus grands. Aucun changement de schéma.

## Décision de capacité

Dix places maximum au début de la bêta. À pleine occupation et à 60 s, la projection reste de **1 200 appels/h** hors erreurs et demandes manuelles. Les mesures à 25 et 50 caractérisent uniquement les limites du modèle. En alpha, vérifier les durées des vrais cycles normaux, le p95 HTTP externe, les 429 et les verrous sur plusieurs heures avant de modifier cette limite.
