# Streaming V1 · Phase 4 · Rapport de préparation à la mise en production

**Avis local favorable à une revue de publication après accord. Le déploiement et l’ouverture publique restent conditionnés aux contrôles ci-dessous.** Le Studio gratuit conserve le mode administrateurs, dix places, huit heures sur 24 par compte et tag et un intervalle de 60 s. Aucune inscription à la bêta ni ouverture publique automatique.

## Changements retenus

- Les sources d’un même réseau déjà reconnues continuent à lire malgré les erreurs de nouveaux liens. Les refus locaux ne consomment plus le plafond global. Limite complémentaire par adresse et empreinte. Les droits et révocations restent vérifiés en base à chaque lecture.
- Le Studio présente les places disponibles, précise la contrainte de quota et distingue l’accès administrateurs de la bêta. Les 25 premières sessions remplacent le chargement de tout l’historique. Le bouton de lecture des bilans précédents conserve l’isolation du compte.
- Le contrôle HTTPS Docker prépare et relit un overlay fictif via Caddy. Il vérifie la confidentialité des réponses et recherche deux marqueurs de test dans les journaux. Le scénario est prêt pour la CI.
- Aucun changement de schéma SQLite, du format de sauvegarde, du suivi à 900 s ou du nombre de processus. L’arrêt immédiat reste inchangé. La collecte finale facultative est [reportée pour éviter une course avec les commandes de session](audit.md#dernière-collecte).

## Preuves

| Contrôle | Constat |
|---|---|
| [Suite Python et parcours Edge](tests.md) | 741 réussites, 4 contrôles Linux ou liens symboliques ignorés, aucun échec. Cinq scénarios graphiques rejoués |
| [Charge et SQLite](performances.md) | 15 simulations de 2, 4 et 8 h entre 1 et 50 lives. 1 048 320 lectures logiques distinctes sur instantané, aucun appel Supercell. Charge ASGI séparée à dix lives, p95 de 462 ms en vagues synchronisées |
| [OBS Studio local](obs.md) | Trois sources navigateur simultanées, quatre modèles, cinq styles, réouverture et reprise sur données de test. Vérification finale en HTTPS encore nécessaire |
| [Sécurité, moteur et quotas](audit.md) | Réservations concurrentes, identités, permissions serveur, fenêtre glissante, réponses tardives, proxy et limites de débit |
| [Sauvegardes](sauvegardes.md) | Quatre générations de copies, chiffrement age, envoi S3 HTTPS local, reprise standard et quarantaine avec volumes simulés |
| [Procédures de publication, déploiement et retour arrière](exploitation.md) | Commandes préparées, aucune publication, fusion ou intervention sur OVH |

## Points bloquants avant déploiement

- [ ] Obtenir la validation du code et les contrôles CI Linux, Docker Compose, HTTPS, cookies, transmission Bearer, journaux, persistance, systemd et restauration.
- [ ] Confirmer sur la cible la topologie Caddy, les adresses de confiance, le worker unique, le volume en service et les réglages effectifs. Ne jamais démarrer une seconde application sur la même base.
- [ ] Vérifier une sauvegarde pré-déploiement chiffrée, les deux reçus distants et la récupération indépendante du lot. Actualiser le validateur sur VPS et poste de reprise. Répéter la migration sur un volume de laboratoire et contrôler l’intégrité.

## Points bloquants avant ouverture publique

- [ ] Terminer les étapes alpha et bêta ci-dessous, y compris les comptes distincts et les réseaux partagés sur HTTPS réel.
- [ ] Vérifier la lisibilité en sortie de stream, la stabilité de la collecte normale et les performances réelles sur plusieurs heures. Confirmer les procédures de suspension, d’arrêt d’urgence et de reprise.
- [ ] Vérifier la rétention des données pseudonymisées et la communication aux utilisateurs. Confirmer que le risque d’occupation d’un tag par un compte qui ne le possède pas est acceptable.

## Checklist d’ouverture progressive

### Alpha personnelle

- [ ] Conserver le mode administrateurs. Démarrer un premier live réel avec le profil principal suivi. Vérifier le relevé de référence, une partie, les variations, les résultats inconnus et le bilan clôturé.
- [ ] Suivre la [procédure OBS](obs.md), comparer les métriques par origine, la mémoire, les délais de collecte, les 429 et les erreurs SQLite. Tester une révocation.
- [ ] Vérifier un nouveau lot de sauvegarde contenant les données Streaming et la continuité du suivi normal.

### Bêta sur invitation

- [ ] Après validation de l’alpha, sélectionner la bêta et inviter progressivement des comptes vérifiés. Garder au maximum dix places. Tester plusieurs lecteurs par personne.
- [ ] Relever les erreurs, les retards, les interruptions, la disponibilité des places, les retours sur le quota et la lisibilité. Vérifier qu’un arrêt individuel laisse les autres lives intacts.
- [ ] Suspendre l’élargissement si le suivi normal ralentit, si les pauses API se répètent ou si des verrous apparaissent. Revenir aux administrateurs si nécessaire, en sachant que les liens devenus inéligibles sont révoqués.

### Comptes vérifiés

- [ ] Après validation explicite, sélectionner le mode comptes vérifiés, conserver dix places et surveiller plusieurs cycles normaux.
- [ ] N’augmenter la capacité que par étapes mesurées sur le VPS. Les simulations à 25 et 50 ne valent pas autorisation.

## Limites et améliorations non bloquantes

La fraîcheur dépend du dernier relevé et de la fenêtre Supercell de 25 parties. Les saisons non identifiables, les événements anciens et les lecteurs hors ligne ont les limites décrites en [phase 2](../phase2/README.md). L’historique par compte peut encore peser sur le calcul du quota à grande échelle. Le rapprochement après suppression ne fonctionne plus si le tag et l’adresse changent ensemble. Le contrôle automatique de propriété Supercell, la dernière collecte combinée et la compatibilité TikTok LIVE Studio restent hors de cette livraison.

## Fichiers et captures

- Application · `app/analytics.py`, `app/streaming.py`, `app/stream_policy.py`, `app/stream_engine.py`, `app/static/studio.js` et `app/templates/streaming/studio.html`.
- Vérification · `tests/test_stream_release.py`, `tests/test_stream_engine.py`, `scripts/check_docker_https.sh`, `scripts/https_test_fixture.py` et `docs/streaming-v1/phase3/browser.cjs`.
- Transmission · `PROJECT_CONTEXT.md`, ce dossier, les bancs [horloge](simulation.py), [lecteurs](readers.py) et [disque](disk.py), ainsi que la [galerie finale](obs.md#captures-finales).

[Studio ordinateur](captures/user-1440.jpg) · [Studio mobile](captures/user-390.jpg) · [Pilotage ordinateur](captures/admin-1440.jpg) · [Pilotage mobile](captures/admin-390.jpg)
