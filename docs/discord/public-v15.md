# BSTracker Discord V1.5

## Installer BSTracker gratuitement dans son club

1. Avec **Gérer le serveur**, ouvre le lien officiel fourni par BSTracker ou le bouton d’installation du profil de l’application Discord. Choisis **Ajouter au serveur**, sélectionne ton serveur et vérifie le nom, le logo et les droits. Le bot utilise seulement Voir les salons, Envoyer des messages, Intégrer des liens et Joindre des fichiers. Refuse toute demande de droit Administrateur.
2. Essaie `/aide` sur le serveur. Elle est privée. Si elle manque, vérifie les permissions du salon, notamment Utiliser les commandes d’application pour les membres, puis laisse Discord actualiser la liste. Les messages directs sont désactivés.
3. Sur un nouveau serveur, les statistiques sont fermées. Une fois un salon ouvert, **les réponses sont publiques par défaut**. Pour démarrer en privé, lance d’abord `/config visibilite mode:privee`.
4. Utilise `/config ajouter salon:#stats` avec un salon textuel existant, puis `/config club tag:2CLUB` avec ton propre tag. Vérifie `/config voir`. Ces réglages exigent Gérer le serveur.
5. Essaie `/club` dans le salon, puis dans un autre où la commande doit être refusée. Les membres peuvent utiliser `prive:Vrai` pour une réponse personnelle. `/config visibilite mode:publique` réactive les publications.
6. Ferme un salon avec `/config retirer`. Avant de désinstaller, utilise `/config reinitialiser confirmer:Vrai` pour effacer tes réglages. Supprime séparément les publications existantes si nécessaire. Les copies téléchargées restent hors du contrôle du bot.

## Propriétaire de l’application

Dans [Installation](https://discord.com/developers/applications), conserver uniquement Guild Install, choisir Discord Provided Link et les scopes bot et applications.commands avec les quatre droits ci-dessus. Laisser les intents privilégiés désactivés. Vérifier Public Bot, puis copier le lien proposé par Discord. [Format officiel du lien](https://docs.discord.com/developers/resources/application#installation-context) également généré dans `/aide` en mode public avec l’Application ID. Aucun jeton dans le lien. Tester avec un second serveur via l’instance unique après activation, avant de diffuser le lien.

Le réglage Public Bot autorise les installations indépendamment du filtrage du processus. Chaque démarrage connecté vérifie l’API avant la synchronisation. Choisir exactement un mode dans l’environnement Compose existant.

| Mode | DISCORD_PUBLIC_MODE | DISCORD_TEST_GUILD | DISCORD_ALLOWED_GUILDS | Synchronisation |
| --- | --- | --- | --- | --- |
| Recette V1.4 | 0 ou absent | un ID | vide | serveur privé |
| Partenaires | 0 ou absent | vide | 1 à 10 ID | ces serveurs |
| Public | 1 | vide | vide | globale, serveurs uniquement |

`DISCORD_BLOCKED_GUILDS` est facultatif, jusqu’à 500 ID. Séparer les identifiants décimaux par des virgules sans espaces. Un ID bloqué et autorisé simultanément, un mode ambigu, un sélecteur manquant ou une valeur invalide empêchent le démarrage. Un blocage refuse aussi l’aide et la configuration. Il conserve les réglages et ne désinstalle pas le bot.

## Qualification hors production

Sur le [commit applicatif f09ac3b](https://github.com/Matfives/BRAWLIPROUT/actions/runs/52509300700/job/162450696764), la qualification Linux a réussi. Le bot a passé 75 tests en 2,793 s. Les tests API Discord, Caddy et auto-collecte ont donné 29 succès en 12,05 s avec un avertissement de dépréciation du client HTTP de test Starlette. Docker Compose a vérifié l’isolation, l’API privée, le retrait, la persistance du volume lors du passage privé vers public et le maintien du conteneur app après arrêt du bot. Passerelle simulée et secrets fictifs.

Sous Windows, 75 tests du bot réussis et 16 tests API réussis avec charge activée. Caddy absent localement, un test ignoré puis validé sous Linux. Sur 100 serveurs simulés simultanément avec lectures retenues, huit lectures admises, 72 refus de concurrence et 20 refus du plafond global. Ces mesures ne prédisent pas la capacité du VPS. L’installation réelle, les événements Discord et la propagation des commandes globales restent à vérifier une fois l’activation décidée.

## Fusion et exploitation

Ouvrir une PR de `feature/discord-public-v1` vers `main`. Vérifier le diff, la qualification Discord Linux et l’absence de modifications Esport. Après validation et fusion manuelle, ouvrir une PR de `main` vers `dev` et la **fusionner par commit de merge** pour conserver les deux historiques. En cas de conflit, partir d’une branche temporaire issue de `origin/dev`, y fusionner `origin/main`, résoudre et tester avant PR vers dev. Ne jamais intégrer dev à main pour cette livraison.

### Activation sur le VPS après fusion

Exemple Bash à exécuter depuis le répertoire V1.4 avec le **même projet**, le même fichier d’environnement, les mêmes secrets et les mêmes options Compose. Adapter la ligne dc si la production utilise -p, --env-file ou des fichiers différents. Vérifier que ps retrouve les conteneurs en service. Sinon arrêter la procédure. Ne jamais lancer un autre projet avec ces secrets.

```bash
set -euo pipefail
test "$(git branch --show-current)" = main
git pull --ff-only origin main
dc=(docker compose -f compose.yaml -f compose.prod.yaml -f compose.discord.yaml --profile discord)
"${dc[@]}" ps
app_before=$("${dc[@]}" ps -q app)
bot_before=$("${dc[@]}" ps -q discord)
test -n "$app_before" && test -n "$bot_before" || exit 1
docker image tag "$(docker inspect -f '{{.Image}}' "$bot_before")" bstracker-discord:avant-v15
"${dc[@]}" build discord
```

Sauvegarder les sélecteurs privés. Dans le fichier d’environnement **déjà employé par Compose**, remplacer les valeurs ci-dessous. Conserver les éventuels ID bloqués. Vérifier que le shell ne surcharge pas ces variables. Le fichier discord_bot/.env.example est un modèle, le bot ne le lit pas automatiquement.

```dotenv
DISCORD_PUBLIC_MODE=1
DISCORD_TEST_GUILD=
DISCORD_ALLOWED_GUILDS=
DISCORD_BLOCKED_GUILDS=
```

Recréer uniquement le bot. Un simple restart ne relit pas les variables.

```bash
"${dc[@]}" config --quiet
"${dc[@]}" up -d --no-deps --no-build --force-recreate --wait --wait-timeout 150 discord
test "$app_before" = "$("${dc[@]}" ps -q app)"
"${dc[@]}" exec -T discord python -m bstracker.health
"${dc[@]}" logs --since 10m --tail 40 --no-color discord
```

Contrôler `/config voir` sur le serveur historique et suivre le guide club sur un serveur neuf. Vérifier aussi le refus d’un membre sans Gérer le serveur, la visibilité depuis un deuxième compte et le refus hors salon. Ne pas modifier le volume discord_config, le backend ou la clé API.

### Fermeture rapide et blocage

1. En cas d’incident, exécuter immédiatement `"${dc[@]}" stop discord`. Vérifier avec `"${dc[@]}" ps -a discord`. Des envois déjà en transit peuvent aboutir.
2. Pour interrompre aussi les nouvelles installations, retirer la diffusion du lien et désactiver Public Bot dans le portail (choisir None pour le lien si nécessaire).
3. Rétablir `DISCORD_PUBLIC_MODE=0`, vider `DISCORD_ALLOWED_GUILDS` et remettre l’ID privé dans `DISCORD_TEST_GUILD`. Pour un blocage ciblé, garder le mode souhaité et ajouter l’ID à `DISCORD_BLOCKED_GUILDS` en le retirant des autorisations éventuelles.
4. Rejouer le bloc de recréation sans build. Contrôler l’accès privé et le refus ailleurs. La synchronisation privée ne supprime pas les [commandes globales](https://docs.discord.com/developers/interactions/application-commands) déjà publiées. Elles peuvent rester visibles, mais le bot vérifie chaque demande. Les commandes locales historiques peuvent aussi subsister en public.
5. Si le bot reste défaillant, le laisser arrêté. Pour rétablir l’image V1.4 avec ses anciens sélecteurs privés, identifier la référence de service avec `docker inspect -f '{{.Config.Image}}' "$("${dc[@]}" ps -aq discord)"`, réétiqueter l’image sauvegardée sous cette référence puis recréer sans build. V1.4 ignore la liste de blocage. Ne jamais supprimer le volume.

## Suivi et limites

Lire les lignes JSON via `"${dc[@]}" logs -f --tail 10 discord`. Au démarrage de la passerelle et chaque minute, guilds indique les installations connues (y compris les serveurs bloqués). joins et leaves comptent les événements reçus, commands les tentatives slash, clicks les navigations traitées, errors les erreurs techniques interceptées, denied les refus fonctionnels, limits les refus de quota et saturated les saturations. Les catégories peuvent se recouper. Comparer les compteurs successifs. Ils repartent à zéro à chaque redémarrage. Événements hors ligne non reconstitués. Aucun contenu, tag ou identifiant dans ces relevés. Rotation Docker de trois fichiers de 5 Mo.

- Une instance, six demandes par utilisateur et par serveur, quarante par serveur, quatre-vingts au total sur dix secondes glissantes. Une lecture de contrôle après rendu consomme aussi le budget partagé de 120 lectures métier par minute. Huit lectures simultanées maximum côté client, deux côté API, deux rendus PNG. Une hausse durable de limits ou saturated peut pénaliser tous les clubs. En cas d’erreurs répétées ou d’impact sur le site, fermer et examiner les journaux.
- Le volume dédié accepte 1 000 configurations de 25 salons au plus. Lecture limitée à 4 096 octets par fichier. À saturation, les modifications et suppressions existantes restent possibles. Les départs conservent les réglages pour éviter une perte accidentelle. Une réinstallation peut donc restaurer les anciens salons. Prévoir une purge contrôlée des configurations obsolètes et suivre le nombre de fichiers avec `"${dc[@]}" exec -T discord python -c 'from pathlib import Path; print(len(list(Path("/state").glob("*.json"))))'`.
- Le seul [intent de passerelle](https://docs.discord.com/developers/events/gateway#gateway-intents) activé est GUILDS. Le cache des serveurs, salons et rôles de discord.py augmente avec les installations. Suivre `docker stats --no-stream "$("${dc[@]}" ps -q discord)"`, les redémarrages et les limites de l’application dans le portail. Le plafond Docker de 384 Mio peut entraîner un arrêt sous pression. Les quotas mémoire du processus se réinitialisent au redémarrage.
- Les cartes publiques déjà envoyées exigent toujours une [suppression manuelle](installation.md#bêta-retrait-et-retour-arrière). Aucun accès SQLite du bot, appel Supercell ajouté, registre nominatif ou migration. Le contrôle de retrait avant publication ne peut pas rappeler un fichier déjà transmis.
