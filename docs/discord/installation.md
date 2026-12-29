# BSTracker Discord V1.4 · Installation et bêta privée

**Procédure future soumise à autorisation.** Exiger une qualification Linux verte sur la révision retenue et l'accord explicite du propriétaire pour créer une application et connecter la recette. Utiliser uniquement des identités fictives. [Bilan V1.4 et conditions de passage](qualification-v14.md).

Pour une installation publique, suivre le [guide V1.5](public-v15.md). La recette V1.5 utilise uniquement GUILDS pour suivre les installations et départs.

## Préparer une recette indépendante

Utiliser un checkout propre sans fichier .env du site, sur une machine de recette Linux. Choisir un projet Compose neuf. Ne jamais associer le projet du site à cette procédure. Prévoir Docker Compose récent acceptant [!override et !reset](https://docs.docker.com/reference/compose-file/merge/), Python 3.14 et deux environnements séparés. Le fichier compose.discord-test.yaml retire les ports, coupe le réseau sortant du backend et désactive son cycle de vie, dont la collecte. Il remplace le volume du site par une archive fictive en lecture seule. Seul le bot possède une sortie réseau pour la passerelle Discord.

~~~bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
python3.14 -m venv discord_bot/.venv
discord_bot/.venv/bin/python -m pip install -r discord_bot/requirements.txt
export DISCORD_FIXTURE="$(mktemp -d)/fixture.sqlite3"
DISCORD_FIXTURE_EXPORT="$DISCORD_FIXTURE" .venv/bin/python -m pytest -q tests/test_discord_api.py::test_end_to_end
test -s "$DISCORD_FIXTURE"
chmod 0444 "$DISCORD_FIXTURE"
dc=(docker compose --env-file /dev/null -p bstdiscordrecette -f compose.yaml -f compose.discord.yaml -f compose.discord-test.yaml)
"${dc[@]}" config --services
"${dc[@]}" --profile discord build
~~~

Arrêter à la première erreur ou si le test est ignoré. Sans profil, seul app doit apparaître. Conserver le même shell Bash. Régénérer dans un dossier neuf pour changer de semaine. Le test produit aussi 14 PNG temporaires. Aucun besoin de jeton Discord pour ce test. La [CI hors ligne](../../.github/workflows/discord-qualification.yml) remplace la connexion par une passerelle simulée.

## Configuration par le propriétaire après autorisation

1. Dans le [Developer Portal](https://discord.com/developers/applications), choisir New Application, nommer l'application « BSTracker Recette » et relever son Application ID. Utiliser un compte protégé et restreindre les membres de l'équipe.
2. Ouvrir Bot, créer l'utilisateur bot si nécessaire, vérifier son identité et laisser désactivés Presence, Server Members et Message Content. Utiliser le Gateway avec les interactions slash et laisser Interactions Endpoint URL vide. En V1.4, le code utilisait Intents.none(). Réserver l'installation au propriétaire en désactivant Public Bot et en choisissant None comme lien public si nécessaire.
3. Dans Installation, activer uniquement Guild Install. Dans OAuth2 URL Generator, choisir les scopes bot et applications.commands. Accorder seulement Voir les salons, Envoyer des messages, Intégrer des liens et Joindre des fichiers. Aucun droit Administrateur, Gérer le serveur ou Gérer les messages pour le bot. Pour les membres testeurs, autoriser Utiliser les commandes d'application. Limiter les permissions du rôle du bot aux salons textuels de recette. [Guide officiel Discord](https://docs.discord.com/developers/quick-start/getting-started) et [scopes OAuth2](https://docs.discord.com/developers/topics/oauth2).
4. Faire ouvrir le lien généré par le propriétaire ayant Gérer le serveur, sélectionner le seul serveur privé de recette et vérifier le résumé des droits. Ne jamais diffuser ce lien. Activer le mode développeur du client Discord pour copier l'identifiant numérique du serveur.
5. Dans Bot, utiliser Reset Token lors de la création du secret. Déposer directement la valeur dans le gestionnaire de secrets du propriétaire. Ne jamais coller le jeton dans un ticket, un dépôt, un argument de commande ou des journaux. Préparer hors Git deux fichiers distincts, ASCII sur une ligne, dossier parent privé et fichiers lisibles par UID 10001, par exemple propriétaire 10001, mode 0400. Le fichier discord-bot contient le jeton Discord. Le fichier discord-api contient au moins 32 octets aléatoires encodés en hexadécimal. Réserver la clé API à FastAPI et au bot. Ne monter le jeton Discord que dans le bot.
6. Définir les chemins et l'identifiant du serveur dans le même shell. La dernière commande établit une **connexion réelle**. Elle nécessite le feu vert explicite de recette.

~~~bash
export DISCORD_API_FILE=/etc/bstracker/discord-api
export DISCORD_BOT_FILE=/etc/bstracker/discord-bot
unset DISCORD_ALLOWED_GUILDS DISCORD_PUBLIC_MODE DISCORD_BLOCKED_GUILDS
read -r -p "ID du serveur de recette " DISCORD_TEST_GUILD
export DISCORD_TEST_GUILD
dc+=(--profile discord)
"${dc[@]}" up -d --wait app
"${dc[@]}" up -d --no-deps --wait --wait-timeout 150 discord
~~~

Le bot teste la clé API avant toute connexion, puis synchronise uniquement la guilde choisie. Une liste absente, invalide ou simultanée avec le mode recette interrompt le démarrage. Contrôler l'état avec `"${dc[@]}" ps`. Si le service boucle ou reste unhealthy, le stopper. Vérifier chemins, UID, horloge, DNS privé, accès à la passerelle et droits sans imprimer les secrets. Ne jamais synchroniser globalement.

## Contrôles d'exploitation

Garder le projet de recette indépendant et les chemins de fichiers dans le même shell. Vérifier la révision à déployer localement avec git rev-parse HEAD et le SHA vert dans GitHub Actions. Ne jamais utiliser un fichier .env ou un volume du site. Les commandes suivantes s'appliquent seulement après autorisation de la connexion.

~~~bash
"${dc[@]}" ps
"${dc[@]}" logs --since 10m --tail 100 --no-color discord
"${dc[@]}" exec -T discord python -m bstracker.health
"${dc[@]}" stop discord
"${dc[@]}" ps app
"${dc[@]}" up -d --no-deps --wait --wait-timeout 150 discord
~~~

Lire les logs dans une console privée. Vérifier les redémarrages et les erreurs génériques. En cas de secret ou donnée de joueur visible, suspendre le service, restreindre le journal et révoquer les clés concernées. Ne pas copier les logs bruts. La sonde attend à la fois la passerelle et la clé interne. Ne jamais activer les traces HTTP détaillées. Le profil Compose explicite ou le ciblage direct de discord peut enclencher une connexion.

Avant une mise à jour autorisée, conserver l'image locale et son ID dans le projet de recette. Exemple avec le nom généré par Compose pour le projet indiqué plus haut.

~~~bash
docker image tag bstdiscordrecette-discord:latest bstdiscordrecette-discord:repli
docker image inspect --format '{{.Id}}' bstdiscordrecette-discord:repli
~~~

Après arrêt, la commande de repli est `docker image tag bstdiscordrecette-discord:repli bstdiscordrecette-discord:latest` suivie du démarrage avec --no-build indiqué en fin de guide. Ne supprimer aucun volume.

## Feuille de recette

- Avec deux utilisateurs, vérifier que /aide reste privée et que /profil est fermé au départ. Seul un responsable disposant de Gérer le serveur peut exécuter /config. Tester un membre ordinaire et les refus sur un autre serveur.
- Dans le salon privé, utiliser /config visibilite mode:privee **avant** /config ajouter salon:#recette. La valeur initiale est publique une fois un salon ouvert. Vérifier /config voir et /config club tag:2CLUB. Refuser les salons vocaux et tout salon non déclaré, même pour une commande privée.
- Sur ordinateur puis mobile, tester /profil, /stats, /ranked, /recap, /progression (7, 30, 90 et tout), /brawlers (quatre tris), /historique (pages et boutons), /profil-complet (cinq PNG), avec 2ABC123. Comparer à AUTRE via /comparer. Tester /club et /classement avec 2CLUB puis sans argument. Vérifier la lisibilité, les données manquantes à froid, les dates, les pièces jointes, le refus de RETIRE et son absence des résultats collectifs. Ne pas suivre les liens externes de profil pendant la recette.
- Passer à /config visibilite mode:publique dans le salon fermé aux tiers. Vérifier avec le second compte la visibilité des PNG, l'absence de mentions, les boutons réservés à l'auteur et le caractère privé de prive:true, des erreurs et de /aide. Révoquer le salon pendant un rendu avec /config retirer, vérifier l'absence de publication. Retirer Joindre des fichiers et refaire le test. Les permissions fournies par Discord sont celles de l'interaction initiale. Vérifier en réel les refus à l'envoi après un changement de rôle.
- Réactiver le salon en privé, recréer seulement discord et contrôler /config voir. Supprimer les messages de test, dissocier le club, exécuter /config reinitialiser confirmer:true et vérifier la fermeture. Consigner plateforme, commande, résultat, durée et anomalie sans identifiant joueur ni capture personnelle.

### Checklist de décision

- [ ] Révision Linux verte, serveur unique privé et aucune interaction globale.
- [ ] Clés montées hors Git, permissions minimales, aucun intent privilégié.
- [ ] Un seul salon de recette et réponses privées vérifiées avec un second compte.
- [ ] Douze commandes et six sous-commandes /config testées sur mobile et ordinateur.
- [ ] Pour 2ABC123, vérifier les parties récentes de Survivant trio aux rangs 3, 4 et 0. Elles doivent donner égalité, défaite et résultat inconnu. Les trophées ne modifient pas ce résultat.
- [ ] Interrompre un rendu, tester les changements de configuration et confirmer l'absence de nouveau message après arrêt. Contrôler les messages déjà en transit.
- [ ] Tester le retrait en public, la suppression par un responsable, le redémarrage, la conservation de la configuration et le repli.
- [ ] Accord explicite du propriétaire avant toute extension.

## Bêta, retrait et retour arrière

Commencer par un serveur interne, puis un club volontaire avec un responsable de suppression joignable et un salon dédié. Attendre 48 h sans incident avant un deuxième club. Ne passer à plusieurs clubs qu'après validation de la confidentialité et de la charge. Vider DISCORD_TEST_GUILD, renseigner DISCORD_ALLOWED_GUILDS avec les seuls IDs décimaux autorisés séparés par des virgules sans espaces, dix entrées maximum, puis recréer uniquement discord. Aucune invitation automatique. Pour retirer un club, fermer ses salons, effacer sa configuration, retirer l'application du serveur, retirer son ID et recréer le bot. Les anciennes commandes peuvent rester visibles tant que l'intégration existe.

Budget par processus de bot de six commandes par personne et quarante par serveur sur dix secondes, huit lectures simultanées et deux rendus PNG. Le backend admet deux lectures métier simultanées et 120 par minute. Un rapport sollicite généralement deux lectures. Conserver une seule instance. Sur fuite, échecs répétés, délais proches de trois secondes ou perturbation du site, suspendre les ajouts et arrêter le bot.

~~~bash
"${dc[@]}" stop discord
~~~

Conserver le volume discord_config. Pour revenir à une version validée, repointer uniquement l'image discord vers son ancien digest ou retaguer l'image locale sauvegardée sous la référence Compose de recette, vérifier la compatibilité des réglages, puis utiliser `"${dc[@]}" up -d --no-build --no-deps --force-recreate --wait discord`. Sans version validée, rester arrêté. Ne jamais lancer down -v sur le site. L'arrêt ne révoque pas les secrets.

**Rotation.** Stopper le bot. En cas de fuite Discord, révoquer via Reset Token et remplacer le fichier privé. Pour la clé interne, invalider l'ancienne des deux côtés. Un montage de fichier peut rester attaché à l'ancien inode après renommage. Recréer app uniquement dans le projet de recette si nécessaire pour remonter la clé, vérifier que l'ancienne est refusée et la nouvelle acceptée, puis recréer discord. Ne pas relancer le site pour un simple arrêt du bot. L'absence de clé backend désactive les routes.

**Retrait.** Appliquer la procédure de retrait du site et vérifier les refus directs et les exclusions collectives. Suspendre les publications du serveur ou arrêter le bot. Le responsable de chaque salon recherche les publications du bot par auteur et période, y compris les comparaisons, classements, coéquipiers, clubs et pièces jointes. Supprimer les messages complets et les copies accessibles. En cas de doute, purger toutes les publications du bot du salon dédié. Faire contrôler par un second responsable et confirmer au demandeur ce qui a été supprimé. Documenter les limites des copies téléchargées ou retransmises, sans promettre leur effacement. Aucun droit de modération supplémentaire pour le bot. Voir la [documentation des messages Discord](https://docs.discord.com/developers/resources/message).

**Registre étudié, non activé.** La recette reste manuelle. Pour plusieurs clubs, envisager une table restreinte aux IDs serveur, salon et message public, avec date de publication et expiration à 30 jours. Enregistrer après envoi, oublier après suppression, ne conserver ni tags, ni auteur, ni requête, ni PNG. Ces IDs restent sensibles. Sans index nominatif, examiner les messages candidats ou supprimer tout le lot. Aligner la purge des publications sur la durée du registre, tester la suppression et les échecs avant extension. Ne pas ouvrir un club sans capacité de suppression vérifiée.
