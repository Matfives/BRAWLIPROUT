# Recette locale V1.1

Les dates, associations de cartes et horaires des captures sont des données de test. Les illustrations proviennent du dépôt. Aucune connexion au jeu, aucun serveur permanent, aucune migration et aucune donnée réelle de joueur.

## Correctif de qualification PR #82

Sur 0ca2f17, [Analytics Linux](https://github.com/Matfives/BRAWLIPROUT/actions/runs/52557694536) et [Docker](https://github.com/Matfives/BRAWLIPROUT/actions/runs/52557694540) ont réussi. Les quatre jobs exécutés couvrent Python/JavaScript/charge, persistance SQLite, sauvegarde et quarantaine, reprise après perte du VPS. La matrice Esport est ignorée par condition de branche. Les exécutions du correctif sont rattachées à son SHA dans [les contrôles de la PR](https://github.com/Matfives/BRAWLIPROUT/pull/82/checks).

Relance Windows du correctif, 64 réussis en 20,17 s dont 20 Map Center, aucun ignoré, un avertissement Starlette. Commande utilisée :

```powershell
python -m pytest -q -rs tests/test_map_center.py tests/test_automated_backup.py tests/test_encrypted_backup.py tests/test_backup_validation.py tests/test_release_compatibility.py --tb=short
```

- Trois tentatives concurrentes pendant la détention du verrou par un processus enfant. Vérification du même fichier, du dernier JSON intact, puis sortie os._exit(23) sans finally, nouvelle publication et temporisation.
- Sauvegarde avec verrou actif, chiffrement et déchiffrement age avec clés temporaires, restauration en quarantaine simulée sans fichiers de rotations. Le scénario Docker vérifie aussi la persistance sur recréation et l’absence des annexes sur restauration SQLite.
- Essai local de retour arrière sur base fictive. Module battle_archive.py extrait de 3ece977 via git archive, dépendances du worktree courant. Lecture identique sous verrou, écriture de deux combats par l’ancien module puis relecture des deux par le nouveau. Cache inchangé. Cet essai ne remplace pas un changement d’image sur VPS.

## Reproduction

Depuis la racine dans un environnement de développement avec requirements-dev.txt. Exécuter les suites séparément, leurs fichiers conftest.py ont le même nom. Pour la suite du bot, installer ses dépendances dans un environnement distinct selon discord_bot/requirements.txt.

```powershell
python -m pytest tests -q -rs
python -m pytest tests/test_map_center.py -q
$env:PYTHONPATH = '.'
$env:BROWSER_CHANNEL = 'msedge'
python docs/map-center-v1.1/capture.py
python docs/map-center-v1.1/bench.py
```

Le script de capture nécessite Playwright Python avec Edge installé, ou Chromium Playwright en omettant BROWSER_CHANNEL. Il utilise un répertoire temporaire, TestClient sans lifespan et intercepte les requêtes de page. Le domaine fictif testserver est servi en mémoire, les autres destinations sont bloquées. Le script régénère les PNG. Pour le bot, lancer `python -m pytest tests -q` depuis discord_bot avec ses dépendances.

## Résultats Windows, Python 3.14

- Application, 919 tests réussis et 27 ignorés en 319,01 s. Un avertissement de dépréciation Starlette TestClient. La suite incluait alors 18 tests Map Center. Le contrôle de séparation des sessions ajouté ensuite est inclus dans la relance ciblée. Les tests ignorés incluent des prérequis locaux ou Linux et des mesures facultatives.
- Map Center, 19 tests réussis. La suite tests/test_map_center.py couvre UTC, heure répétée au changement d’heure, passage d’année, expiration inclusive, doublons, absence ou corruption du cache, limites, refus d’accès, maintenance, timeout, 429, dernier succès conservé, rédacteurs concurrents, visite anonyme et compte connecté. POST refusé, pas de requête du collecteur ni d’archive créée par un visiteur anonyme.
- Bot Discord, 75 tests et 34 sous-tests réussis dans l’environnement dédié.
- Edge sans interface, trois boutons et comptages 4 / 1 / 0 aux quatre largeurs, aucun débordement horizontal ni erreur JavaScript. Horloge avancée pour vérifier le changement d’événement, le vieillissement et l’expiration. Vérification du cache absent puis corrompu et du lien historique UX V1 sur desktop.
- Le premier essai global dans le bac à sable a rencontré des refus de création de liens physiques dans les sauvegardes et des erreurs de simulateurs. La relance Windows native sur fixtures est la référence pour la régression.

## Captures du scénario fictif

[Desktop 1440 px](1440.png) · [Mobile 320 px](320.png) · [Mobile 375 px](375.png) · [Mobile 390 px](390.png)

## Temps de lecture

Mesure de 300 lectures après préchauffage, Windows sous bac à sable pendant les tests. Fichier JSON, validation et construction de la vue, sans rendu HTML ni HTTP. Même ID connu à des instants distincts. Ces mesures locales ne prédisent pas la latence du VPS.

| Événements | Octets | Médiane | P95 |
|---:|---:|---:|---:|
| 12 | 1 914 | 5,52 ms | 11,62 ms |
| 128 | 19 894 | 36,54 ms | 66,52 ms |

Avant activation, vérifier le contrat officiel et les conditions d’utilisation, les événements spéciaux, l’horloge du serveur, le volume partagé, les droits du répertoire et le coût sur VPS. Exécuter également les tests Linux spécifiques au déploiement.
