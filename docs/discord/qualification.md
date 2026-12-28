# BSTracker · Qualification Discord V1.3

Départ vérifié à 759bb3377ce1b7887a4a6a1559350721edb62382 sur feature/discord-bot-v1, worktree bstracker-discord-v1 propre. Aucun rapprochement avec Analytics V3. Travail Windows local sur archives synthétiques, sans accès VPS, données réelles, Supercell, Discord ou déploiement. Aucun changement de collecte, de Caddy en exploitation, du Compose par défaut ou d'Umami.

## Décision

- **GO pour lancer la qualification Linux hors ligne** dans un environnement isolé. Docker, Podman et WSL indisponibles ici. Le fonctionnement Linux reste à démontrer.
- **NO GO pour connecter la recette Discord privée.** Attendre le passage complet de la CI, la vérification des permissions des fichiers secrets et du volume, une procédure de retrait répétée à blanc et l'autorisation du propriétaire. La recette devra utiliser le projet synthétique du [guide d'installation](installation.md).
- **NO GO pour les clubs.** Tester d'abord le client mobile et ordinateur, les restrictions de serveur, les suppressions, les quotas, le retour arrière, le coût des doubles lectures et l'impact sur les écritures. En particulier, reproduire sous Linux les expirations observées à 15 000 parties et éliminer toute perturbation significative des écritures avant partage d'une archive avec le site.

## Architecture finale

Le [Dockerfile](../../discord_bot/Dockerfile) produit une image Python 3.14 indépendante, restreinte au code du bot et à ses ressources, avec contrôle des dépendances. Par défaut, l'image affiche une aide fictive puis s'arrête. Le [complément Compose](../../compose.discord.yaml) lance connect uniquement en activant discord ou en ciblant explicitement ce service, selon les [profils Compose](https://docs.docker.com/compose/how-tos/profiles/). Sans aucun complément, le site garde son comportement et ne reçoit aucune clé. Inclure le complément même sans profil ajoute déjà au backend le réseau et la clé. Pour une désactivation totale, omettre le complément. L'arrêt indépendant du bot laisse le backend disponible.

La passerelle Discord utilise la sortie discord_out. Le bot envoie ses GET à FastAPI sur discord_private, réseau interne uniquement. L'exception HTTP requiert le drapeau Docker et l'origine exacte http://app:8000. Le trafic y circule en clair. Réserver ce réseau à un hôte de confiance, ne jamais y attacher un tiers et exiger HTTPS hors de ce périmètre. Aucun nouveau port, aucun montage SQLite, secret Supercell ou socket Docker dans le bot. La sortie ne constitue pas un filtrage des destinations Internet. Seul FastAPI ouvre l'archive en lecture seule pour les routes Discord. Le [complément de recette](../../compose.discord-test.yaml) impose une base fictive, aucun port publié et aucun ordonnanceur. La CI coupe aussi la sortie réseau du bot.

Un processus non privilégié 10001, racine en lecture seule, tmpfs 16 Mio, capacités supprimées, élévation interdite. Seul /state conserve les réglages JSON par serveur, sans images. Budget proposé de 384 Mio, 1,5 CPU et 48 processus ou threads. Journaux json-file de 5 Mo sur trois fichiers. Redémarrage unless-stopped. Le bot teste GET /internal/discord/v1/health avant connexion puis toutes les dix secondes lorsque la passerelle est prête. La sonde utilise la clé en mémoire et attend 204 sous trois secondes. Le conteneur vérifie un témoin temporaire de moins de 30 secondes toutes les 30 secondes, avec trois échecs après la période initiale de 60 secondes. Un état unhealthy nécessite une intervention si le processus reste vivant. La sonde ne garantit ni l'intégrité de SQLite ni les permissions d'un salon.

## Contrôles effectués

- 68 tests unittest réussis dans discord_bot, avertissements transformés en erreurs. Synchronisation limitée aux serveurs choisis, refus de liste vide ou ambiguë au démarrage, accès administratif, permissions de pièces jointes, retrait et révocation du salon en cours de génération, persistance par relecture du fichier, erreurs et délais de l'API. Les tests simulent les interactions.
- 11 tests ciblés pytest réussis en 16,08 s, dont intégration Uvicorn locale, 14 PNG et export exclusif de 2 256 896 octets. Quatre essais de charge ignorés dans cette commande et exécutés séparément avec succès en 21,68 s. Un avertissement de dépréciation Starlette TestClient/httpx. La suite intégrale du site n'a pas été relancée pour V1.3.
- Caddy 2.11.9 réel en boucle locale. Les blocs de routage du dépôt sont conservés avec ports, hôte, autorité TLS temporaire et amont témoin locaux. Le client vérifie le certificat sans installation dans le système. 48 requêtes sur chemins protégés, HTTP et HTTPS, GET/HEAD/POST, huit variantes dont casse, encodages, traversée normalisée et doubles barres. Aucune n'atteint l'amont. Trois contrôles publics vérifient 308, 403 et 200, dont suppression de deux en-têtes internes falsifiés. Couverture limitée à cette matrice. Clé absente, trop courte, invalide et remplacée testées séparément dans FastAPI, par fichier et environnement. Révocation réelle d'un jeton Discord non testée.
- Ruff sans erreur sur le routeur et les deux tests backend. Lecture YAML, analyse Bash sans exécution et compilation des scripts Python intégrés réussies. La [CI Linux](../../.github/workflows/discord-qualification.yml) est préparée, non déclenchée. Restent non exécutés le rendu effectif de Compose, la construction, les droits UID, le DNS et les réseaux, les secrets montés, la fermeture des ports, les limites cgroup, la sonde en conteneur, la recréation avec persistance et la continuité d'app après arrêt. Confirmer également la rotation effective des journaux, la reprise après panne et la consommation durable sous Linux.

## Mesures Windows

Une observation par cas, sans prétention de percentile. Le processus pytest inclut FastAPI, TestClient, les données synthétiques et les threads. Le temps CPU cumulé englobe les sondes concurrentes. RSS échantillonnée toutes les 5 ms, pics potentiellement sous-estimés. Une lecture de profil complet, puis deux en concurrence. Le temps représente la fin du lot. Site et écriture sont mesurés en série dans un autre thread, avec GET /robots.txt puis insertion et commit dans une table isolée du même fichier SQLite. L'écriture simule la contention du collecteur uniquement. Le contrôle HTTP léger ne représente pas une page statistique lourde.

| Parties | Lectures | Résultats HTTP | Durée / CPU en ms | RSS début / pic Mio | Site seul / chargé ms | Écriture seule / chargée ms |
|---:|---:|---|---:|---:|---:|---:|
| 1 000 | 1 | 200 | 139 / 125 | 88 / 91 | 16,3 / 30,2 | 17,1 / 126,7 |
| 1 000 | 2 | 200 + 200 | 239 / 297 | 91 / 96 | 16,3 / 28,3 | 17,1 / 227,0 |
| 10 000 | 1 | 200 | 944 / 891 | 98 / 122 | 14,1 / 20,5 | 15,2 / 1 000,1 |
| 10 000 | 2 | 200 + 200 | 2 094 / 2 328 | 101 / 155 | 14,1 / 24,4 | 15,2 / 2 089,4 |
| 15 000 | 1 | 200 | 1 294 / 1 234 | 112 / 138 | 13,9 / 20,4 | 16,3 / 1 324,6 |
| 15 000 | 2 | 503 + 200 | 3 038 / 3 250 | 114 / 186 | 13,9 / 26,0 | 16,3 / 3 068,3 |
| 50 000 | 1 | 503 | 227 / 234 | 127 / 128 | 17,9 / 18,9 | 15,8 / 237,0 |
| 50 000 | 2 | 503 + 503 | 236 / 406 | 126 / 130 | 17,9 / 25,3 | 15,8 / 264,7 |

Le 503 à 15 000 est compatible avec le délai de trois secondes. L'API masque volontairement ses erreurs, la cause précise n'est pas instrumentée. À 50 000 le garde-fou refuse le rapport complet. Après remplacement du cache applicatif par un Collector vide sans démarrage, profil et stats répondent 200 aux quatre tailles, profil complet 200 jusqu'à 15 000 puis 503. Le nom et les données de compte sans observation persistée peuvent manquer. Le cache disque du système reste chaud.

| Rendus de cinq PNG demandés | RSS début / pic Mio | Durée / CPU en ms | Résultat |
|---:|---:|---:|---|
| 1 | 70 / 96 | 660 / 531 | 5 PNG |
| 2 | 74 / 120 | 714 / 1 141 | 10 PNG |
| 3 | 74 / 121 | 714 / 1 109 | 10 PNG et 1 refus immédiat |

Bot initialisé hors connexion, données Demo fixes déjà validées. Le rendu ne reçoit jamais les milliers de lignes brutes. Les chiffres excluent la passerelle et le transfert. Une publication PNG réelle ajoute deux lectures métier avec vérification de visibilité et de stabilité des données. Prévoir provisoirement 384 Mio pour le bot et tester 256 Mio de marge supplémentaire au-dessus du pic habituel du site. Ces enveloppes sont des hypothèses à valider sous charge Linux.

## Au-delà de 15 000

Conserver le plafond actuel, les 24 Mio et le délai. Prototyper dans la couche statistique partagée une pagination par clé stable (date, identifiant), par exemple 500 parties par transaction courte. Borner octets, temps, cardinalités et mémoire totale, relâcher la lecture entre lots et détecter tout changement de version de l'archive. Reprendre uniquement sur une vue cohérente. Accumuler les compteurs exacts avant les ratios et classements, traiter séparément les séries entre lots et les fenêtres temporelles. Réévaluer les retraits avant chaque reprise et publication. Invalider tout agrégat concerné, ne jamais présenter un préfixe comme un total. Comparer aux services web sur petites archives puis mesurer sur 50 000 avec écritures concurrentes, insertions tardives et retraits. Aucun changement de cadence ni nouveau collecteur.

## Reproduire

Installer psutil dans les deux environnements de développement. Depuis la racine, définir CADDY_BIN vers l'exécutable local et BSTRACKER_BENCH=1, puis lancer python -m pytest -qs tests/test_discord_api.py tests/test_discord_caddy.py avec le Python du site. Depuis discord_bot, lancer python -W error -m unittest discover -s tests puis python bench_png.py avec son propre Python. Vérifier les codes et les mesures imprimés, car un essai de charge réussi peut inclure des 503 contrôlés.
