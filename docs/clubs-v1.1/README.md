# Clubs V1.1 — Historique et records

Base de travail `origin/dev` à ee45e19, après Analytics V3.2 et Map Center V1.2.2. Pas de changement Discord. Aucun appel au service de jeu, aucune opération de production.

## Ce que mesure la fiche

Les cartes France et Monde affichent le dernier rang valide, l’heure du dernier essai et le meilleur rang archivé, daté de sa première occurrence en cas d’égalité. Un gain est positif. Aujourd’hui compare au premier rang observé depuis minuit à Paris, avec deux positions au minimum. La semaine compare à la dernière observation au plus tard 168 heures auparavant, tolérance de 1,5 intervalle. Un rang manquant ne devient jamais 201 pour un calcul de variation.

Les courbes sur 24 h, 7, 30 ou 90 jours sont inversées, à échelle propre à chaque zone. Une entrée ou sortie des Top 10, 50, 100 et 200 nécessite deux collectes complètes consécutives, espacées de 1,5 intervalle au maximum. Le premier point seul ne prouve aucun passage. Un relevé périmé, suspendu ou incomplet donne « Indisponible ». Un échec HTTP ou réseau donne « Erreur API ». Seule une liste complète récente sans le tag donne « Hors Top 200 ».

## Audit des compositions

La table existante club_snapshots est organisée par (tag, observed), sans rowid. snapshot enregistre le JSON validé de la composition, le rôle et les trophées, avec l’heure UTC. Seuls les clubs suivis ont une archive. La base locale de démonstration disponible ne contenait pas cette table. L’audit porte sur le schéma, les écritures et les fixtures SQLite, sans extrapolation de la couverture réelle.

Aucun stockage supplémentaire pour les membres. La fiche réutilise les instantanés chargés par observations et respecte les retraits de profils. Une première présence est une borne basse d’ancienneté. Les arrivées et les retours sont bornés par les deux relevés. Deux absences consécutives confirment un départ dont la borne haute reste la première absence. Une absence isolée ne prouve ni départ ni retour. Une composition invalide ou un écart supérieur à 1,5 fois la cadence configurée remet à zéro les déductions de continuité. Les pauses courtes, les changements historiques de cadence et les mouvements entre deux observations sont indétectables. Le bilan Analytics et les récapitulatifs existants conservent leurs calculs.

## Contrat et limites à confirmer

Le [portail officiel](https://developer.brawlstars.com/#/documentation) est dynamique et son schéma courant n’a pas pu être lu directement. Le [schéma Swagger recopié en avril 2026](https://gist.github.com/Darkiee12/96b25934b775a2393328891384a57bb1) et le [client généré](https://github.com/izanagi1995/brawlstarsapi/blob/master/docs/RankingsApi.md) décrivent GET /v1/rankings/{countryCode}/clubs avec authentification Bearer, FR ou global, limit et un seul curseur after ou before. Champs documentés par cette copie : tag, name, badgeId, memberCount, trophies, rank. Le seuil 429 dépend du jeton. Aucun quota numérique garanti n’a été vérifié.

L’implémentation suppose items et paging.cursors.after. Confirmer l’enveloppe, la taille maximale des pages, la continuité des rangs et le quota du jeton dans le portail avant activation. 200 est la profondeur choisie pour ce sprint. Quatre pages maximum par zone, aucun suivi de curseur externe, abandon sans publication partielle si doublon, trou ou curseur manquant. Les trophées égaux gardent leur rang fourni. Deux rangs identiques rendent le relevé ambigu.

Les [conditions générales](https://supercell.com/en/terms-of-service/) et la [politique de contenu](https://supercell.com/en/fan-content-policy/) ne suffisent pas à confirmer la durée autorisée de conservation des résultats concernant des clubs non inscrits. Obtenir cette confirmation et valider la durée avant tout usage réel. La collecte proposée conserve uniquement tag du club, zone, heure UTC du cycle, rang et trophées, sans noms ni membres, pour tout le Top 200. Aucune purge automatique ajoutée.

## Coût marginal

Un seul planning avec verrou local et contrôle de la dernière collecte FR, sans multiplication par les clubs ni par les visiteurs. Les recherches initiales de fiches non suivies gardent le comportement existant. Les liens de période lisent uniquement SQLite ou le cache. Pause commune vérifiée avant chaque page. Au premier 429, report partagé selon Retry-After ou 60 secondes et aucune relance immédiate.

Pour un intervalle I en minutes, 1440/I cycles par jour en régime régulier. À 30 minutes, 96 appels par jour avec une page par zone, 384 au plafond de quatre pages. Au repos, zéro. Le temps de traitement, les pauses et les échecs peuvent réduire les volumes.

| Durée | Appels usuels | Plafond | Positions | Relevés FR + Monde | SQLite en Mo décimaux |
|---|---:|---:|---:|---:|---:|
| 30 jours | 2 880 | 11 520 | 576 000 | 2 880 | 20,66 |
| 365 jours | 35 040 | 140 160 | 7 008 000 | 35 040 | 251,37 |
| 1 095 jours | 105 120 | 420 480 | 21 024 000 | 105 120 | 754,10 |

Mesure Windows Python 3.14 sur base neuve, tags de dix caractères, 200 clubs stables par zone. 20 660 224 octets après 30 jours simulés en une transaction de 6,23 s. Sur 21 lectures des deux classements et records pour 7 jours, médiane et 95e percentile de 4,91 et 5,36 ms pour un club classé, 2,92 et 3,24 ms pour un absent. Hors rendu et lecture des compositions. Les clés primaires couvrent la plage de temps par zone et les relevés par tag. Le record parcourt les positions du club sur toute sa durée. Les chiffres annuels sont des projections linéaires hors journaux, fragmentation, copies et sauvegardes. La taille des tags et le renouvellement des clubs influent sur le résultat.

## Activation et retour arrière

Collecte désactivée par défaut. Le [validateur de restauration](restauration.md) prend en charge les deux tables facultatives. Le planificateur teste le validateur embarqué avant toute collecte et refuse un schéma local partiel ou incompatible. Avant activation, vérifier les copies autonomes sur l’hôte et le poste de reprise, tester la restauration isolée et confirmer le contrat Supercell.

Après ces contrôles, configurer BRAWL_CLUB_RANK_ENABLED=1 et BRAWL_CLUB_RANK_INTERVAL_MINUTES=30 (minimum 5), conserver la clé de collecte existante et redémarrer le service applicatif. Contrôler les métriques « classements clubs », les deux états et la fraîcheur. Pour arrêter, remettre la valeur à 0 et redémarrer. Les archives restent consultables. Pour revenir au code précédent, conserver la base, suivre la procédure de restauration liée et ne pas supprimer de table.

## Recette hors ligne

Les fixtures de tests/test_club_history.py utilisent httpx.MockTransport. Pour régénérer les vues, définir CLUB_OUT sur un dossier temporaire existant puis exécuter `python -m pytest tests/test_club_history.py` et `node docs/clubs-v1.1/captures.cjs` avec Edge et playwright-core disponibles. Le script bloque les ressources externes, vérifie les erreurs JavaScript et le débordement horizontal. Les hauteurs s’adaptent à la section. Pour les mesures, placer la racine dans PYTHONPATH et exécuter `python docs/clubs-v1.1/mesures.py`.

| Vue fictive | Mobile | Ordinateur |
|---|---|---|
| Classé | [375](classe-375.png) | [1366](classe-1366.png) |
| Hors Top 200 | [375](absent-375.png) | [1366](absent-1366.png) |
| Courbes | [375](historique-375.png) | [1366](historique-1366.png) |
| Membres | [375](membres-375.png) | [1366](membres-1366.png) |


## Résultats

- Suite existante `python -m pytest tests -q -rs` pendant le développement, 957 réussites, 27 ignorés et un avertissement de dépréciation Starlette. Les exclusions couvrent des mesures facultatives, Discord, Caddy, OpenSSL, systemd et les liens symboliques Windows. Les tests applicatifs incluent Clubs, Analytics, Esport et Map Center.
- Nouvelle exécution ciblée sur test_clubs.py, test_daily_rush.py et test_club_history.py, 34 réussites dont 9 nouveaux cas. Couverture des bornes, retours, ruptures, rôles, minuit parisien, égalité du record, fraîcheur, curseur encodé, doublons, réponse courte, 429 et 503. La copie SQLite conserve les positions. Le refus initial de la quarantaine a été corrigé depuis cette première recette. La [qualification du correctif](restauration.md) couvre désormais les archives anciennes et nouvelles avec ou sans rotations, ainsi que le rejet des schémas incompatibles.
- `node --test tests/test_insights.cjs tests/test_analytics_script.cjs tests/test_daily_rush.cjs` donne 8 réussites. Edge a vérifié huit vues Clubs sans débordement horizontal ni erreur JavaScript. Les autres pages sont couvertes par les suites applicatives, sans nouvelle inspection visuelle exhaustive.
