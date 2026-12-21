# Audit du moteur, des quotas et de la sécurité

## Arbitrage et fin de session

- `app/stream_engine.py` sérialise les commandes avec le verrou du moteur et `BEGIN IMMEDIATE`. Les index uniques partiels par compte et par tag protègent aussi les insertions concurrentes. Le décompte global et la réservation sont dans la même transaction. Les tests ASGI donnent un succès et deux conflits sur une collision de compte et de tag, puis un seul succès pour la dernière place. Une baisse de capacité laisse finir les réservations déjà actives.
- Le tag dont l’échéance est la plus ancienne passe en premier, avec au moins une seconde entre départs planifiés. Quatre paires profil/journal au maximum, deux places au plus pour les départs accélérés, 200 ms d’espacement des paires pendant les lives. Une paire peut avoir deux requêtes simultanées. Les consultations ordinaires partagent les places restantes avec le suivi normal. La priorité est une réserve de capacité, sans garantie stricte de latence.
- `app/config.py` et `compose.yaml` conservent 900 secondes par défaut **après le cycle normal**. La durée de traitement et les suspensions s’ajoutent. Vérifier la valeur effective sur le VPS. Les profils et actualisations de `app/main.py` passent par `collect` ou `collect_recent`. `profile_result` lit le cache ou rejoint une tâche. Les demandes d’un tag en vol rejoignent cette tâche. La réutilisation standard sur un tag de live dure 60 s, indépendamment du choix 60/90/120 s du planificateur. Seule la commande manuelle du Studio administrateur dispose de la garde de 5 s. Une consultation ne reçoit pas ce privilège.
- Un 429 suspend le collecteur de joueurs pour toutes ses origines. Le délai explicite est respecté, sinon l’attente croît jusqu’à 900 s. Les tâches déjà parties peuvent finir. Les clubs ont leur propre service. Les compteurs API sont imputés à l’origine ayant lancé la paire, par tranches horaires en mémoire. Le pilotage affiche l’origine Streaming seule et une estimation séparée.
- Arrêt individuel, retrait de droit, expiration et arrêt général interdisent les nouveaux départs lorsque les réservations sont retirées. Une requête déjà transmise ne peut pas être récupérée. Le retour vérifie la génération, le compte, les droits et l’échéance avant écriture du bilan. Le test de réponse tardive retrouve le bilan inchangé. Le changement de profil dans une autre transaction peut précéder de quelques secondes le prochain contrôle du planificateur. L’accès à l’overlay consulte immédiatement la base.
- La réinitialisation archive et réserve dans une transaction qui s’annule en cas de refus. Au redémarrage, les sessions ouvertes deviennent interrompues, sans reprise accélérée. À la fermeture, les boucles sont annulées et attendues, y compris les tâches d’archivage en cours. Un seul planificateur est indispensable. La reprise de plusieurs instances n’est pas prise en charge.

## Quotas sur 24 heures glissantes

Pour chaque identité, additionner les secondes des sessions comprises entre maintenant moins 86 400 secondes et maintenant. Pour une session active, borner la fin à l’échéance. Le plus grand temps consommé entre compte et tag fixe le solde. Une demande de quatre heures peut être raccourcie. Une prolongation exige une heure entière disponible et respecte la borne de huit heures depuis le départ.

| Cas contrôlé | Résultat |
|---|---|
| Réinitialiser après une heure sur deux | Une heure reste disponible |
| Effacer après 90 minutes et revenir avec le même tag ou courriel vérifié | 30 minutes disponibles dans les deux cas |
| Sortie progressive du premier intervalle | 600 secondes récupérées 600 secondes après le premier anniversaire de 24 h |
| Réduction à deux heures après 7 300 s, puis remontée à huit | Live clos, solde nul, puis 21 500 s disponibles sans redémarrage |
| Profil remplacé | Session close et URL révoquée. Le quota du compte subsiste |
| Interruption ou restauration | Durée conservée jusqu’à la clôture bornée. Aucun redémarrage automatique |
| Purge | Les intervalles inutiles sortent immédiatement du calcul et sont supprimés physiquement au prochain nettoyage |

Les empreintes salées séparées du courriel et du tag sont **pseudonymisées**. Le sel et les horaires restent en base. La purge intervient à la suppression, au démarrage, à la restauration et environ chaque minute lorsque le moteur fonctionne. Un arrêt du service peut retarder la purge physique. Un double changement de courriel et de tag échappe au rapprochement. L’association d’un tag ne prouve pas sa propriété et un autre compte peut donc occuper ce tag. Voir [rétention et reprise](sauvegardes.md).

## Isolation

| Surface | Règle et contrôle |
|---|---|
| Compte | Session serveur et CSRF pour les écritures. Session relue en transaction. Les paramètres et bilans dépendent du compte de session, y compris la pagination par identifiant |
| Utilisateur | Adresse vérifiée, profil principal, mode adéquat et absence de suspension. Un autre tag est refusé. Un visiteur peut lire le guide |
| Administration | Dépendance administrateur, confirmation et CSRF. Les actions relisent le rôle en base. L’arrêt ciblé vérifie identifiant et génération |
| Changement de mode | Clôture et révocation des liens devenus inéligibles, même hors live. Un retour en mode vérifié ne réactive pas le lien |
| Contenu | Options et champs sur liste fermée, bornes numériques, couleurs hexadécimales, titre limité à 42 caractères. Jinja échappe les attributs, le navigateur insère le titre avec `textContent`. Un titre contenant des balises est traité comme texte |
| Source | Secret aléatoire dans le fragment, Bearer uniquement sur la lecture, empreinte SHA-256 en base. Génération publique dérivée, champs filtrés et événements du modèle. Aucun cookie requis. Un texte saisi dans l’overlay est public pour les détenteurs du lien |

Les lecteurs ne démarrent aucune session, écriture de quota ni collecte. Tests de rotation, refus, suspension, perte de vérification, anciens onglets, révocation, accès croisés et horodatage du fichier inchangé. Les réponses privées utilisent `no-store` et `no-referrer`. Le document autonome ne charge pas Umami. Les routes overlay, Studio et administration sont exclues explicitement. Les icônes externes peuvent joindre le CDN Brawlify, qui voit alors l’adresse réseau du lecteur. Le fragment reste local et aucun référent n’est transmis. Les valeurs sont absentes des journaux applicatifs examinés. Ne jamais journaliser Authorization, les corps, le contenu du presse-papiers ou un export de scène.

## Reverse proxy et adresses partagées

Le Compose de production retire les ports de l’application. Caddy est le seul frontal. `FORWARDED_ALLOW_IPS` vise uniquement son adresse statique, validée hors de la plage dynamique. Uvicorn est lancé avec un worker et `--no-access-log`. Le Caddyfile versionné ne définit aucun journal d’accès. L’application utilise `request.client.host`. Un test du middleware Uvicorn confirme que des en-têtes différents envoyés directement ne changent pas le compteur. Le proxy autorisé distingue deux clients. Si un autre frontal précède Caddy, revalider la chaîne avant ouverture.

**Défaut corrigé.** Les demandes déjà limitées consommaient le plafond global, et trente erreurs d’un même réseau interrompaient également les bonnes sources. Les refus locaux sont maintenant vérifiés avant incrément global. Par minute fixe, 30 échecs ou vérifications inconnues simultanées par IP, 120 lectures par couple IP et empreinte, 2 400 par IP et 12 000 par processus. Les sources reconnues dans la minute courante ou précédente conservent leur droit de tenter une lecture malgré les échecs d’autres clients. SQLite revalide chaque lecture, révocation comprise. Les ensembles temporaires gardent des empreintes et adresses, aucun secret brut.

Limites résiduelles sur les réseaux partagés. Une nouvelle source peut devoir attendre la fenêtre suivante. Les plafonds agrégés restent communs et une attaque distribuée n’est pas couverte par ce mécanisme local. Le contrôle Docker ajoute une lecture avec un marqueur fictif via les deux clients HTTPS et recherche les marqueurs d’en-tête et de réponse dans les journaux app et Caddy. Ce contrôle doit encore tourner sous Linux.

## Dernière collecte

Conserver **Actualiser les statistiques**, contrôler le dernier succès puis **Terminer**. Aucune collecte automatique à la clôture. Un clic combiné devrait attendre une réponse avec délai borné sans conserver le verrou, gérer une demande mutualisée ou refusée et clôturer uniquement la génération encore active, même après expiration, réinitialisation, suspension ou arrêt concurrent. Un enchaînement automatique des deux boutons pourrait figer un relevé incomplet ou fermer le mauvais live. Cette coordination est reportée. L’arrêt immédiat reste disponible.
