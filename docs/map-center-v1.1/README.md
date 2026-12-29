# Map Center V1.1

## Décision de périmètre

La page publique `/map-center` présente les événements temporaires du dernier instantané local. Sans alimentation, elle affiche « Aucune rotation reçue ». Les visites, changements d’onglet et actualisations ne contactent jamais Supercell. Le lancement automatique reste désactivé. Aucune migration, modification des sauvegardes, activation Esport ou intégration Discord.

Base vérifiée le 29 décembre 2026 après fetch. `origin/dev` à 3ece977 et `origin/main` à 2a941d0 ont le même arbre. Le commit supplémentaire sur main est la fusion #81. Travail isolé sur `feature/map-center-v1-foundations`.

## Audit des sources

Le [portail officiel Supercell](https://developer.brawlstars.com/#/documentation) charge [Swagger UI](https://developer.brawlstars.com/api-docs/index.html). L’adresse du schéma provient de la session connectée via game-api-url. La tentative anonyme sur /v1/swagger.json a renvoyé accessDenied. Aucun accès au schéma authentifié, aucun appel de rotation réel ni utilisation de clé. Le contrat ci-dessous reste à confirmer officiellement. La [référence BrawlStats, EventRotation et Event](https://brawlstats.readthedocs.io/en/latest/api.html#brawlstats.models.EventRotation) constitue une source secondaire.

| Sujet | Ce que V1.1 peut exploiter | Limite |
|---|---|---|
| Rotation actuelle | BrawlStats décrit une liste d’événements avec début, fin, emplacement et événement. L’adaptateur teste GET /v1/events/rotation avec une liste JSON fictive. | La route et le format brut ne sont pas certifiés sur une réponse réelle. |
| Horaires | startTime et endTime avec fuseau explicite, convertis en UTC. En cours si début ≤ maintenant < fin. | Pas de durée par défaut. Une borne manquante ou inversée invalide le lot. |
| Identité | event.id numérique quand fourni, event.map et event.mode textuels, comme dans le journal local. | slotId désigne un emplacement. Aucun identifiant numérique de mode ni stabilité universelle de l’ID de carte établie. |
| À venir | Seulement les débuts strictement futurs présents dans le lot. | Aucun nombre de créneaux ni horizon garanti. Une liste vide ne prouve pas l’absence d’événements en jeu. |
| Classé | Onglet séparé, état indisponible. | Aucune source de pool saisonnier confirmée. Ni les rotations, ni les parties classées observées, ni le catalogue ne prouvent l’éligibilité. |
| Accès et charge | app/brawl_api.py utilise Bearer et signale les contraintes d’IP, 401/403, 429 et indisponibilités. | Quota numérique, règles de redistribution et budget partagé à valider avec Supercell avant activation. |

## Audit du dépôt

- FastAPI dans app/main.py, Jinja et contexte commun de session. La route synchrone lit le disque dans le pool de threads. Navigation historique dans base.html et navigation UX V2 dans ux/navigation.html, accessible par Menu sur mobile. Les réponses HTML restent privées et non stockables car le bandeau peut contenir le compte connecté.
- Le cycle applicatif démarre déjà les tâches de collecte, de clubs et de streaming. app/collection.py gère les profils, les journaux, un cache de recherche de 60 s et la temporisation. L’intervalle par défaut est 900 s. Aucune source de rotation trouvée. BrawlClient._get attend un dictionnaire et traite les erreurs métier joueur/club. La liste publique a donc son propre lecteur, avec la même URL de base et le parseur Retry-After existant.
- Les pages /modes, /cartes et /modes/{mode}/carte ont des variantes locales, personnelles et publiques. Elles décrivent un historique à trophées avec filtres, distinct du calendrier. Les conserver comme référence pour les analyses. Aucun résultat de joueur dans le cache partagé.
- SQLite conserve battles par (player_tag, battle_key), avec battle_time, archived_at et payload. Les index temporels ne garantissent pas une lecture bornée par mode. Le journal archivé dépend du suivi et peut être incomplet. app/battle_archive.py permet une fenêtre temporelle. Pour une future fiche, limiter aussi les lignes candidates en SQL avant filtrage JSON et afficher la couverture. Ne jamais agréger tous les comptes à la visite.
- app/trophy_map_stats.py fournit filtres, modes, brawlers et rapports. La classification reste celle de battle_stats.battle_outcome et showdown_placements. V1.1 ne calcule aucun score. Les historiques classés et les données Esport restent séparés.
- 1 399 entrées dans app/data/map_previews.json avec images WebP mutualisées dans map_previews.zip, 24 icônes de mode et 111 portraits locaux. find_map_preview privilégie l’ID, puis le nom non ambigu uniquement en absence d’ID. Réutilisation de /cartes/apercu/{image_id}.webp, cache HTTP de 1 h, MODE_ICONS, MODE_LABELS et present_mode. Les variantes Survivant gardent leur libellé et utilisent l’icône commune. Aucun téléchargement.

## Fonctionnement et exploitation

Le module app/map_center.py lit un fichier voisin de l’archive, par exemple battles.rotations.json. Sur un VPS unique, tous les processus voient le même fichier si le répertoire est partagé. Aucun accès aux batailles pour construire la vue. L’instantané contient les champs normalisés, l’heure de collecte, le prochain essai autorisé et un indicateur d’erreur. Les corps d’erreur, secrets et données de compte en sont exclus.

La commande facultative `python -m app.map_center` exige MAP_CENTER_TEST_TOKEN dédié dans l’environnement. Elle ne réutilise pas la clé du collecteur. À réserver à une future validation autorisée dans un environnement isolé. Ne rien planifier. Aucun appel de cette commande n’est nécessaire pour la recette.

- Au plus une tentative par 900 s en fonctionnement normal, soit quatre par heure, indépendamment du trafic. Ce choix conservateur reprend la cadence locale par défaut. Il ne représente ni un quota officiel ni une prédiction de rotation. Dès 15 min, l’interface signale les données anciennes. Les fins dépassées disparaissent même si le serveur reste indisponible.
- Le prototype 0ca2f17 créait un témoin exclusif supprimé en sortie. Un arrêt brutal empêchait toute reprise. Le correctif utilise un fichier permanent .rotations.guard et un verrou noyau non bloquant (flock Linux, premier octet via msvcrt sous Windows). La fermeture du descripteur, y compris à la mort du processus, libère le verrou. Ne jamais effacer ni remplacer ce fichier, même ancien. Les concurrents reçoivent busy. Le JSON est publié par remplacement atomique depuis le même répertoire. Une interruption avant remplacement peut laisser un temporaire inutilisé. Un problème d’écriture laisse l’ancien fichier et ne garantit plus la persistance du délai de reprise.
- HTTPX sans redirections, connexion 5 s, inactivité 10 s, aucune relance immédiate. En cas de 429, maximum entre 900 s et Retry-After. Les autres échecs conservent le dernier lot avec alerte. Plafonds locaux de 256 Kio et 128 événements. Un lot vide, entièrement expiré ou malformé est rejeté en bloc pour éviter une suppression silencieuse. Un seul événement atypique peut donc bloquer la mise à jour.
- Le navigateur convertit les dates dans son fuseau et recalcule chaque seconde depuis l’heure du serveur et le temps écoulé. Les onglets n’effectuent aucune requête de données. Le temps de livraison HTML et un changement manuel de l’horloge peuvent décaler l’affichage. Une page ouverte ne découvre un nouvel instantané qu’au rechargement. JavaScript requis pour les onglets et le décompte.

## Volume et retour arrière

compose.yaml monte data sur /data et fixe BRAWL_DB_PATH à /data/battles.sqlite3. Les fichiers battles.rotations.json et battles.rotations.guard survivent à une recréation sur le même volume local. Le mécanisme suppose un système de fichiers local avec verrouillage et renommage atomique. Aucun changement de schéma ni de montage.

scripts/brawliprout_backup.py prend un instantané SQLite puis compresse et chiffre cette base avec age. Le cache est jetable et reste hors sauvegarde. Restaurer sur un nouveau volume vide comme prévu par le script. Un volume contenant seulement des fichiers de rotations est déjà non vide. La page repart sans données après restauration, sans déclencher de collecte.

Pour un retour à dev 3ece977, arrêter la commande manuelle éventuelle puis changer d’image en conservant le volume. L’ancien code ignore les fichiers annexes. Ne jamais faire cohabiter les rédacteurs du prototype et du correctif, car leurs protocoles diffèrent. Le correctif ignore tout ancien .rotations.lock sans le supprimer. Un retour au prototype 0ca2f17 réintroduirait sa limitation en cas de témoin résiduel. Garder la commande désactivée sur cette révision.

## Sprint proposé V1.2, sous validation humaine

1. **Contrat et droits.** Lire le Swagger authentifié avec un accès de test autorisé, confirmer route, champs facultatifs, événements spéciaux, quotas, diffusion des données et licences des images. Documenter les écarts sur des exemples expurgés. Mesurer l’horizon observé sur plusieurs changements de journée sans le présenter comme garanti.
2. **Alimentation.** Faire approuver la cadence et le budget commun. Étudier l’insertion dans le cycle existant avec temporisation partagée, sans nouvelle boucle. Tester concurrence multi-processus, panne disque, verrou orphelin et 429. Exiger zéro appel utilisateur, un indicateur d’âge et une désactivation indépendante.
3. **Fiche carte et mode.** Définir une clé mode brut + ID confirmé, gérer homonymes et anciens journaux sans ID. Réutiliser les aperçus et les liens protégés des analyses. Prototyper uniquement sur données fictives une lecture par joueur, période et nombre de lignes bornés. Mesurer EXPLAIN QUERY PLAN puis demander validation avant toute évolution de schéma.
4. **Confidentialité et qualification.** Vérifier propriétaire, visiteur, tag retiré et sessions croisées. Réutiliser battle_outcome pour tous les formats Showdown. Tester les deux navigations, les fuseaux, les images indisponibles et la navigation clavier. Critère de sortie, aucune donnée privée dans la réponse d’un tiers ou le cache public.
5. **Classé et extensions.** Exiger une source datée, attribuée et validée par saison avant de remplir l’onglet. À défaut conserver l’état indisponible. Une future couche Community Meta pourra joindre des agrégats séparés par clé de carte et mode. Aucun agrégat ni recommandation inclus dans ce sprint.

Voir [la recette et ses résultats](recette.md).
