# Phase 3 · Contrôles et consommation mesurée

## Résultats locaux

- **55 tests Python ciblés réussis**, incluant les 14 scénarios de tests/test_stream_multi.py avec ses paramètres de charge.
- **Suite complète sur le commit applicatif 3bb8a8e sous Windows, 731 réussis, 4 ignorés et aucun échec en 375,24 s.** Deux contrôles nécessitent les liens symboliques indisponibles ici et deux autres concernent systemd sous Linux. Un avertissement de dépréciation de Starlette TestClient et httpx demeure.
- **Edge** sur les gabarits de test du Studio utilisateur et du pilotage à 320, 390, 768, 1280, 1440 et 1920 px. Contrôles du débordement horizontal, de la présence du quota et de la marque, de l’absence de sélection de tag et de lien administrateur chez le membre, des confirmations du panneau et des cinq commandes d’arrêt.
- Rejeu des 96 combinaisons de phase 1 et du scénario graphique de phase 2, incluant la perte réseau, la révocation, la visibilité de la marque pendant la célébration, les raccourcis et l’absence de rejeu des événements.
- Edge relié à FastAPI sur une base temporaire, sans infrastructure ni appel réel vers Supercell. Le parcours de phase 2 est passé trois fois de suite après correction de la lecture SQLite. Le scénario de phase 3 utilise trois clients isolés sur la même application. Il vérifie l’accès initial limité, l’ouverture aux comptes vérifiés par le formulaire administrateur, la création du lien, le premier relevé automatique, la supervision, l’arrêt d’urgence, le refus d’accès et la disparition de l’overlay.

Ces contrôles sont distincts des essais OBS et de production prévus en phase 4.

## Mesures simulées

Le test paramétré `test_load` contrôle les tâches et la base avec une horloge simulée. Il fait progresser chaque tag actif sur **deux relevés**, espacés de 60 s, avec une seconde entre les départs simulés. Deux profils supplémentaires reçoivent chacun une collecte normale. Deux clients sans connexion consultent ensuite chaque source. Le test vérifie les compteurs d’origine, les variations dans les bilans et la longueur de la liste de requêtes HTTP interceptées avant et après lecture OBS.

| Lives | Requêtes Streaming | Requêtes normales | Manuelles | Lectures des sources | Appels Supercell dus aux lectures | Total Supercell simulé |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 4 | 4 | 0 | 2 | 0 | 8 |
| 5 | 20 | 4 | 0 | 10 | 0 | 24 |
| 10 | 40 | 4 | 0 | 20 | 0 | 44 |

La demande d’un onzième compte a reçu un conflit 409. Un test antérieur rejoué simule également 1 440 lectures sur une heure, 120 appels pour un streamer et huit pour un second joueur au rythme normal.

La **projection théorique** pour dix places occupées en continu est de 1 200 appels par heure à 60 s, 800 à 90 s ou 600 à 120 s. Ces projections supposent deux appels par collecte et excluent les actualisations manuelles, les délais de traitement et les interruptions. Elles ne constituent ni un quota officiel ni une mesure de capacité VPS.

## Cas couverts

| Domaine | Contrôles |
| --- | --- |
| Accès | Visiteur, adresse non vérifiée, absence de profil, bêta, vérifié, administrateur, absence de confirmation, CSRF, acteur suspendu et rétabli |
| Réservation | Démarrages ASGI simultanés, collisions compte et tag, capacité globale également imposée à l’administrateur, réduction sans expulsion |
| Isolation | Réglages, historiques, identifiants de génération d’un autre compte, token individuel, changement de profil, perte de vérification, arrêt ciblé et désactivation globale |
| Quota | Réservation tronquée, prolongation refusée, réinitialisation, suppression et recréation avec même adresse ou même tag, épuisement puis libération partielle et purge |
| Collecteur | Tâches partagées, répétition via Studio et routes de profil, 429 simulé avec délai de 180 s partagé, reprise, autres utilisateurs et redémarrage avec plusieurs réservations |
| Reprise | Copie historique, préservation des identifiants, annulation sur relation invalide, index manquant, jetons et sessions neutralisés, préférences et quota après suppression en restauration standard et quarantaine |
| OBS | Lecture sans cookie, refus des jetons révoqués et limitation d’une série de jetons invalides |
| Verrouillage | Lecture du quota et de l’historique dans une seule transaction. Le test de régression interdit l’ouverture d’une seconde connexion pour ce bilan. |

Les scénarios de sauvegarde sont locaux. Les outils de chiffrement et d’externalisation restent inchangés. Le contrôle final en conditions réelles est reporté.

## Reproduire sous Windows

Depuis la racine du dépôt, avec le venv du projet, Edge, playwright-core résolvable depuis Node et OpenSSL disponible pour la suite complète. Les captures HTML et réponses de test intermédiaires sont écrites dans .pytest_cache. Les scripts de phase 1 et 2 utilisent des répertoires de sortie distincts pour conserver leurs anciennes captures.

```powershell
$env:STUDIO_CAPTURE = '1'
.\.venv\Scripts\python.exe -m pytest -q tests/test_stream_multi.py tests/test_stream_engine.py tests/test_streaming.py tests/test_primary_collect.py tests/test_admin_v2.py tests/test_ux_navigation.py
Remove-Item Env:STUDIO_CAPTURE
$env:STUDIO_OUT = '.pytest_cache/phase1-recheck'
$env:STUDIO_PHASE2_OUT = '.pytest_cache/phase2-recheck'
node docs/streaming-v1/phase1/browser.cjs
node docs/streaming-v1/phase2/browser.cjs
node docs/streaming-v1/phase2/live_ui.cjs
node docs/streaming-v1/phase3/browser.cjs
node docs/streaming-v1/phase3/live_ui.cjs
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short
```

[Captures](browser.cjs) · [Parcours à trois clients](live_ui.cjs) · [Pont TestClient](../phase2/live_bridge.py)
