# Discord V1.2 · Intégration locale et bêta V1.3

Référence Product UX V2.1 b3d1de5. Les [onze opérations HTTP](api.md) relient les commandes au [routeur FastAPI](../../app/discord_api.py). Les [projections](../../app/discord_data.py) consultent uniquement le profil déjà en mémoire et une transaction SQLite en lecture seule. La cadence, les comptes et Umami restent inchangés. Aucun accès du bot au fichier du site ou à Supercell.

## Reproduire la recette

Depuis la racine du worktree sous Windows avec Python 3.14 et deux environnements séparés, sans .env de production.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
python -m venv discord_bot/.venv
.\discord_bot\.venv\Scripts\python.exe -m pip install -r discord_bot/requirements.txt
.\.venv\Scripts\python.exe -m pytest -q -rs tests
Push-Location discord_bot
.\.venv\Scripts\python.exe -W error -m unittest discover -s tests
Pop-Location
$env:DISCORD_DEMO_PATH = Join-Path $PWD 'build/discord-api'
.\.venv\Scripts\python.exe -m pytest -q -rs tests/test_discord_api.py
```

Le [test](../../tests/test_discord_api.py) crée une archive temporaire, charge des profils fictifs dans le cache du collecteur existant et lance Uvicorn sur un port aléatoire de 127.0.0.1 sans démarrer le planificateur. Un jeton aléatoire est transmis en mémoire. Le [processus bot](../../discord_bot/integration.py) effectue de vrais GET, valide les schémas, génère les cartes et capture les envois simulés. L’absence de l’environnement du bot fait ignorer le test de bout en bout. Le transport HTTP local est limité au banc d’essai. Le mode connecté exige HTTPS.

### Galerie de la recette API

Les 14 PNG sont fictifs. L’archive contient 3 200 parties dont 1 600 en Classé, 134 relevés de trophées et prestige, 31 relevés classés et un changement de saison. L’historique atteint la page 640.

- Profil complet · [identité](demo-api/profil-complet-1.png), [courbes](demo-api/profil-complet-2.png), [bilan](demo-api/profil-complet-3.png), [détails](demo-api/profil-complet-4.png), [équipe](demo-api/profil-complet-5.png).
- Joueur · [profil](demo-api/profil.png), [stats](demo-api/stats.png), [progression](demo-api/progression.png), [Classé](demo-api/ranked.png), [brawlers](demo-api/brawlers.png), [récap](demo-api/recap.png).
- Communauté · [club](demo-api/club.png), [classement](demo-api/classement.png), [comparaison](demo-api/comparer.png).

## Choix et limites

- Le backend requiert BSTRACKER_API_TOKEN dédié, ASCII imprimable de 32 caractères minimum, et le marqueur X-BSTracker-Internal égal à discord-v1. Le marqueur est public et ne remplace jamais le Bearer. Comparaison par secrets.compare_digest. Token absent ou trop court, service fermé. Caddy refuse /internal/* et supprime le marqueur avant proxy. Ne jamais exposer directement le port FastAPI. Interdire les journaux bruts de requêtes et en-têtes.
- Double lecture pour chaque rendu, contrôle des retraits avant consultation et avant réponse, validation des données et du salon après rendu. Le filtre du site exclut les coéquipiers retirés. L’effectif et l’activité portent sur les membres visibles. Un membre retiré masque les trophées de son instantané et suspend la variation collective si un point est concerné. Les copies déjà transmises ne sont pas révocables par ce contrôle.
- Classements et bilans réutilisent summarize_entries, les compteurs BattleResults, le calcul de prestige et la détection des remises à zéro par brawler. La semaine terminée utilise weekly.player_week et la référence antérieure au lundi de Product UX V2.1. Les fenêtres glissantes sont ancrées au dernier relevé connu. Les séries longues conservent leurs extrémités, leurs extrema et les ruptures.
- En cache froid, certaines informations de carrière, le pseudo et le club peuvent manquer. Aucun rafraîchissement forcé. Un profil sans trace et sans cache est indisponible. Aucun avatar distant. Les dates d’activité et de collecte peuvent différer.
- Deux calculs simultanés et 120 lectures par minute par processus. Budget de trois secondes avec interruption SQLite et contrôle avant réponse, sans arrêt forcé du code Python. Pour les agrégations en mémoire, refus au-delà de 15 000 parties ou 24 Mio de JSON sélectionné. Les pages du journal restent accessibles séparément. Prévoir des agrégats incrémentaux avant de dépasser ce plafond. Aucun bilan silencieusement tronqué.
- Estimation initiale du bot pour une petite bêta · 256 à 384 Mio de RAM, 0,25 à 0,5 vCPU et 512 Mio de disque plus le volume de configuration. Prévoir une marge supplémentaire côté FastAPI pour deux désérialisations concurrentes. Mesurer le pic réel sous Linux avant toute ouverture.

## Résultats Windows

Régression du site lancée séparément avant ajout des tests d’intégration · 782 réussis et 20 ignorés en 386,96 s. Reprise des trois modules concernés avec OpenSSL fourni par Git · 48 réussis et 4 ignorés en 72,93 s, dont deux contrôles systemd et deux de liens symboliques. Ne pas additionner ces deux exécutions. Suite dédiée FastAPI · 9 réussis en 18,12 s. Suite du bot · 64 réussis en 9,614 s. Avertissement de dépréciation de TestClient avec httpx. Caddy contrôlé par inspection et test de configuration statique uniquement. Aucun accès réel à Discord ni à la production.

## Consignes pour le sprint V1.3

1. Repartir du worktree Discord, vérifier le SHA et préserver les autres sprints. Construire les images sous Linux et rejouer les suites avec OpenSSL, systemd et les liens symboliques disponibles.
2. Préparer un réseau privé de recette et un point d’entrée HTTPS interne distinct du Caddy public. Injecter uniquement le secret de service partagé et les secrets Discord de recette dans les services concernés. Monter /state pour les configurations, sans SQLite côté bot. Valider Caddy avec son binaire puis tester le refus HTTP et HTTPS, y compris avec le marqueur fourni.
3. Vérifier la rotation des secrets, les journaux, les retraits pendant une génération, les performances des pages profondes, la charge des rapports concurrents et les budgets mémoire. Mesurer p95, erreurs 429 et 503 et impact sur le collecteur.
4. Après autorisation, installer une application Discord de recette dédiée sans droits administrateur, limiter la synchronisation à DISCORD_TEST_GUILD, vérifier les pièces jointes, les salons autorisés et les réponses privées sur mobile et ordinateur. Utiliser uniquement des profils fictifs au départ.
5. Avant invitation de clubs, tester deux serveurs isolés, documenter suppression des anciennes publications et retour arrière par arrêt du bot et révocation du secret interne. Aucune publication globale ou mise en production sans décision explicite.
