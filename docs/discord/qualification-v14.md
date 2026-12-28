# BSTracker Discord V1.4 · Qualification Linux et préparation privée

Branche feature/discord-bot-v1 dans bstracker-discord-v1. [Guide d’installation et checklist](installation.md) · [Contrat API](api.md) · [Qualification Linux initiale](https://github.com/Matfives/BRAWLIPROUT/actions/runs/52376905299) · [Historique des qualifications](https://github.com/Matfives/BRAWLIPROUT/actions/workflows/discord-qualification.yml).

## Périmètre

Départ propre à 171f34082948b02165173e2a1372ad591c24fcea. Après fetch, origin/main correspond à 820402e5d1f85f59b36d00e73657590524dc1ca3. Audit de 56 fichiers modifiés depuis la base commune, 2 056 ajouts et 95 retraits. Fusion sans conflit dans un worktree détaché. Les 47 tests sélectionnés y passent et son arbre Git est identique à la fusion locale 11d86c6. Worktree d'essai retiré. Aucun changement de main ou dev, ni de la cadence, des workers, du moteur SQLite, du stockage ou d'Umami. Pas de PR requise. Le push de cette seule branche déclenche discord-qualification.yml. Aucune action sur le VPS, les données de production, Supercell ou une application Discord.

888d89e conserve le format brut des matchs et l'événement jusqu'à battle_outcome. Le calcul du site appelle showdown_rank et placement_outcome. Le regroupement des modes d'affichage passe par summarize_entries. Le filtre classé conserve les modes du rapport classé web. L'historique masque les rangs Survivant invalides. Le bot consomme les totaux de l'API et partage le même calcul de taux entre texte et PNG. Les autres commandes restent des projections des courbes, identités et effectifs existants. Aucun résultat n'est inféré d'un delta de trophées.

| Format | Victoire | Égalité | Défaite |
|---|---|---|---|
| Solo | 1 à 4 | 5 | 6 à 10 |
| Duo | 1 à 2 | 3 | 4 à 5 |
| Trio | 1 à 2 | 3 | 4 |

La nouvelle archive de contrôle couvre toutes les places standard et deux rangs inconnus par format, malgré une variation positive. Elle donne 8 victoires, 8 défaites, 3 égalités et 6 inconnus, donc 50 % sur 16 décisions. Vérifications sur le rapport hebdomadaire web, profil complet, récapitulatif, progression, statistiques, brawlers, cartes, modes et historique. La recette Uvicorn inspecte les données trio réellement passées au générateur, exécute les commandes simulées et vérifie 14 PNG de 1080 × 1080. Il s'agit de contrôles des données et des fichiers, sans lecture des pixels par OCR.

## Résultats de référence

Le [job Linux du site](https://github.com/Matfives/BRAWLIPROUT/actions/runs/52376905299/job/162007153418) du commit 0d33e06c4359fbf24c1405eee4fd915f4d5694b3 donne 854 tests réussis et 7 ignorés en 106,98 s. Ces sept cas correspondent aux cinq mesures volontaires, à l'intégration et à Caddy, tous exécutés dans le [job Discord](https://github.com/Matfives/BRAWLIPROUT/actions/runs/52376905299/job/162007153059). Il donne 17 tests API, Caddy et charge en 12,40 s, puis 69 tests du bot en 3,53 s. Les 22 tests de recette Analytics et les 6 tests JavaScript réussissent également. Les suites se recouvrent, ne pas additionner ces compteurs. Tests Linux obligatoires confirmés sur les archives symboliques, les droits des credentials systemd, la lecture du seul contenu chiffré et le refus d'une cible de restauration symbolique. Avertissement de dépréciation Starlette TestClient/httpx.

Un test Windows lancé dans un ordre inhabituel a révélé que le serveur Uvicorn de test écrasait le seuil du logger global, masquant cinq avertissements attendus. La fixture désactive désormais temporairement le seul journal d'accès. Le même ordre donne 72 réussites et cinq mesures séparées. La dernière qualification rejoue aussi les tests du collecteur après le serveur HTTP. Vérifier la conclusion verte pour le SHA retenu avant toute installation.

## Docker et sécurité

Deux images construites et exécutées sous Linux. Passerelle simulée, aucune sortie Internet des services de test, sonde authentifiée réelle sur le réseau interne, lecture du profil et refus du profil retiré. Contrôles de l'UID 10001, des montages, du système de fichiers en lecture seule, de la mémoire, des CPU, de l'absence de port publié par le bot, de la rotation configurée et de l'absence des valeurs des deux secrets fictifs dans les journaux Compose. Le bot recréé retrouve son canal et le site répond HTTP 200 après son arrêt. Aucun volume supprimé. Hors test, le bot dispose d'une sortie pour Discord, qui ne constitue pas un filtrage des destinations.

Caddy réel avec autorité éphémère locale, HTTP et HTTPS, huit variantes de chemins, trois méthodes et vérification de la suppression d'en-têtes internes dupliqués. 48 requêtes internes bloquées et trois contrôles publics. Le test du cycle de vie normal avec transport simulé exige exactement un ordonnanceur de collecte. Le projet de recette démarre volontairement FastAPI sans cycle de vie et donc sans collecte. Aucun collecteur dans le bot.

Les contrôles couvrent retrait et changement de salon pendant le rendu, double lecture avant envoi, permissions, quotas, secrets absents ou remplacés et panne du backend. Le bot signale son arrêt avant de fermer le moteur de rendu, puis refuse de publier les résultats en attente. Un message déjà transmis au réseau reste potentiellement visible. Les permissions fournies par Discord sont celles de l'interaction initiale. En cas de retrait, suspendre, rechercher dans chaque salon les messages personnels et collectifs, supprimer messages et copies accessibles, puis faire vérifier par une seconde personne. Sans registre, la recherche peut être incomplète. Les téléchargements externes ne peuvent être rappelés.

## Mesures ponctuelles Linux

Données issues du premier passage vert ci-dessus. RSS du processus de test échantillonnée toutes les 5 ms, CPU cumulé et durée du lot en millisecondes. Les écritures comprennent la connexion, l'insertion et le commit. Elles ne mesurent pas exclusivement le temps passé dans les verrous. Une ou deux lectures de profil complet, avec contrôle HTTP léger puis écriture sur le même fichier. Aucun percentile ni promesse de débit.

| Parties | API 1 / 2 ms | CPU 1 / 2 ms | Pic RSS 1 / 2 Mio | Écriture seule / avec 1 / avec 2 ms | HTTP |
|---:|---:|---:|---:|---:|---|
| 1 000 | 44 / 83 | 43 / 95 | 92 / 95 | 1,0 / 15,1 / 67,7 | 200 |
| 10 000 | 317 / 753 | 319 / 829 | 131 / 175 | 0,9 / 71,1 / 147,2 | 200 |
| 15 000 | 464 / 1 095 | 467 / 1 211 | 152 / 210 | 0,8 / 61,6 / 255,3 | 200 |
| 50 000 | 48 / 60 | 50 / 107 | 121 / 125 | 1,2 / 54,8 / 55,4 | 503 protégé |

À froid, profil et stats répondent aux quatre tailles, profil complet jusqu'à 15 000. Le garde-fou de 15 000 parties, les 24 Mio et les trois secondes sont conservés. Une lecture complète gardait la transaction jusqu'à la fin des agrégations Python. Le profil complet matérialise désormais les lignes bornées et les courbes dans le même instantané puis termine la transaction de lecture avant de décoder les JSON. Aucune modification globale. Le pic mémoire augmente car les lignes brutes sont conservées pendant le calcul.

| Parties | Écriture avec deux profils avant / après sur le même poste Windows, ms |
|---:|---:|
| 1 000 | 125,4 / 82,3 |
| 10 000 | 1 200,9 / 226,7 |
| 15 000 | 1 770,6 / 271,0 |
| 50 000 | 130,5 / 141,2 |

À 15 000, le pic Windows passe de 187 à 203 Mio. À 50 000 le refus intervient avant l'optimisation et l'écriture n'est pas accélérée. La pointe de 3 068 ms de V1.3 n'est pas une référence contrôlée sur la même charge système.

En charge mixte Linux, accueil 32 ms, page Analytics authentifiée 492 ms, profil de 10 000 parties 491 ms, insertion simulée via save_battles 70 ms. Le second processus rend dix PNG à partir de la réponse précédente de la même archive en 385 ms, CPU 705 ms et pic 120 Mio. La page Analytics lit un second joueur fictif de 1 000 parties. Le test Analytics distinct à 50 000 parties mesure le collecteur simulé à 9 ms avant, 441 ms pendant la navigation et 7 ms après. La contention résiduelle importe aussi hors Discord.

Hors charge mixte, bot initialisé à 68 Mio. Cinq PNG en 259 ms, CPU 261 ms, pic 97 Mio. Dix PNG en 275 ms, CPU 493 ms, pic 121 Mio. Avec trois demandes, deux rapports terminés et un refus immédiat. Conserver les limites proposées de 384 Mio et 1,5 CPU pour une seule instance. Ces mesures Python hors connexion ne couvrent pas la passerelle ni le transfert des fichiers.

## Décision de recette

Après succès de la dernière révision, avis favorable à une revue d'intégration et à une première recette privée autorisée, dans le seul projet synthétique du [guide](installation.md). Une fusion ou connexion réelle reste soumise à accord explicite. Avant les clubs, répéter les mesures sous charge soutenue, vérifier permissions et rendu sur les deux clients, retirer une publication test, observer la contention et répéter le repli. Aucun feu vert public.
