# Phase 2 · Validation locale

## Résultats

- **41 tests ciblés réussis** sur le Studio, le moteur, le collecteur normal, l’administration et la navigation UX V2.
- **Suite complète sur 1d76e37 sous Windows, 717 réussis, 4 ignorés et aucun échec en 300,31 s.** Deux contrôles de liens symboliques indisponibles et deux contrôles propres à systemd dans test_offsite_backup.py et test_offsite_recovery.py restent à rejouer sous Linux. Un avertissement de dépréciation Starlette TestClient et httpx.
- Edge, scénario de phase 1 rejoué. Les quatre modèles, quatre dispositions et six largeurs (320, 390, 768, 1024, 1280 et 1920 px) donnent 96 combinaisons sans débordement horizontal du document. Signature, cinq barres, mouvement réduit, perte d’image, erreur 503, reprise et révocation contrôlés.
- Edge, phase 2. Contrôle du Studio en session à 320, 390, 768, 1280, 1440 et 1920 px, tag verrouillé, ELO synchronisé dans l’en-tête, deux raccourcis, historique et bilan. Sur une rafale de cinq événements simulés, quatre animations consécutives sont retenues. Aucun rejeu après les lectures suivantes ou le rechargement du lecteur.
- Parcours Edge vers FastAPI via TestClient. Le compte de test est administrateur et la source utilise un second client sans connexion. Création de l’URL, démarrage avec ordonnanceur, prolongation, application de l’objectif sur la même URL, réinitialisation confirmée, arrêt, deux archives et révocation vérifiés. Aucune écoute réseau côté FastAPI.

## Matrice Python

| Situation | Vérification |
| --- | --- |
| Deux départs simultanés | Une création et un conflit 409 sur la même boucle ASGI |
| Accès | Rôle administrateur, CSRF, joueur verrouillé, commande d’une génération précédente refusée |
| Arrêt et expiration | Réveil, arrêt pendant une requête, réponse tardive ignorée pour le bilan, données archivées, collecte ordinaire possible ensuite |
| Durées et historique | Prolongations jusqu’à huit heures, confirmation de réinitialisation, deux lignes distinctes, redémarrage sans reprise |
| Comptes et reprise | Retrait des droits, suppression par cascade, compatibilité ancienne copie, restauration standard et quarantaine, rejet d’index absent |
| Arbitrage | Chevauchement automatique, manuel et Streaming, appels rapprochés, report de la prochaine échéance, second joueur indépendant |
| Incidents | 403, 503, délai réseau dépassé, 429 explicite et repli croissant sans délai fourni, conservation des valeurs sur réponse partielle |
| Statistiques | Doublons, dates antérieures, Survivant, égalité, résultat inconnu, taux sur décisions, séries, prestige, référence tardive et journal de 25 parties |
| Événements | Victoire, défaite, série, progression, objectif, variation agrégée, modification de cible sans réinitialisation et changement de saison |

## Consommation mesurée sur une heure simulée

Le scénario `test_one_hour_and_two_sources` avance l’horloge par pas de cinq secondes. Les réponses Supercell sont fournies par httpx.MockTransport. Les deux sources lisent le même état via la route ASGI. Un second joueur reçoit le cycle ordinaire et le joueur du live est aussi présenté à cet arbitre tous les quarts d’heure.

| Origine | Profil | Journal | Total Supercell simulé |
| --- | ---: | ---: | ---: |
| Tag du live, 60 échéances | 60 | 60 | 120 |
| Même tag, 4 passages normaux après les échéances | 0 | 0 | 0 |
| Autre tag, 4 passages normaux | 4 | 4 | 8 |
| Deux sources, 1 440 lectures Brawliprout au total | 0 | 0 | 0 |
| **Total** | **64** | **64** | **128** |

Le test vérifie les compteurs d’origine et la longueur de la liste des requêtes HTTP simulées. Il ne mesure pas la latence ni la capacité réelle de Supercell. Les actualisations manuelles distantes de plus de cinq secondes peuvent ajouter des appels et décaler l’échéance suivante.

## Reproduction sous Windows

Depuis la racine, avec le venv du projet, OpenSSL disponible et un environnement Node ayant accès à playwright-core et Edge. Les contrôles graphiques restent en dehors des dépendances de production.

```powershell
$env:STUDIO_CAPTURE = '1'
.\.venv\Scripts\python.exe -m pytest -q tests/test_stream_engine.py tests/test_streaming.py tests/test_primary_collect.py tests/test_admin_v2.py tests/test_ux_navigation.py
Remove-Item Env:STUDIO_CAPTURE
$env:STUDIO_OUT = '.pytest_cache/phase1-recheck'
node docs/streaming-v1/phase1/browser.cjs
Remove-Item Env:STUDIO_OUT
node docs/streaming-v1/phase2/browser.cjs
node docs/streaming-v1/phase2/live_ui.cjs
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short
```

[Captures et contrôles d’affichage](browser.cjs) utilise les réponses de tests isolées sous .pytest_cache et les images UX V2 locales. Le [parcours de commande](live_ui.cjs) dialogue avec le [pont Python](live_bridge.py) par flux standard. Il crée une base temporaire, utilise des identifiants de test éphémères et intercepte les appels externes. Aucun secret ni lien privé ne doit être ajouté aux captures.
