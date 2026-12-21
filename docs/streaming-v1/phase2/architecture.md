# Moteur de session

## Du Studio à la source

Le routeur de `app/streaming.py` hérite de la dépendance administrateur sur `/admin`. Le serveur vérifie le CSRF pour chaque commande et relit le rôle dans la transaction d’écriture. Le joueur du live est figé. Une tentative de modification de tag renvoie 409. Le champ de génération privé protège également contre les commandes issues d’un ancien onglet. La réinitialisation demande une confirmation, termine l’ancien live et insère le nouveau dans la même transaction.

La durée par défaut est de quatre heures. Le choix au démarrage ou à la réinitialisation couvre deux, quatre, six ou huit heures. Prolonger ajoute une heure à l’échéance existante sans dépasser huit heures depuis le départ. Modifier la durée du formulaire seul change la préférence pour le prochain démarrage.

La boucle `StreamingEngine.run` démarre avec la durée de vie FastAPI. Elle dort hors session. Une commande la réveille. Pendant le live, elle vérifie l’état en base au plus tard toutes les cinq secondes et attend l’échéance si celle-ci est plus proche. Seule une session réservée peut lancer une tâche accélérée. Le départ et le résultat sont séparés pour que l’arrêt ne soit pas bloqué par le réseau. L’arrêt manuel retire la réservation, réveille la boucle et laisse finir l’archivage partagé. L’expiration clôture à l’heure prévue. Un résultat n’entre dans le bilan que si sa génération est encore active et si l’échéance n’est pas passée dans la transaction.

Le retrait du rôle administrateur révoque le lien et clôture le live. La suppression du compte efface ses sessions par cascade. Un démarrage de serveur classe une ligne active résiduelle comme interrompue. Le dernier bilan du même joueur continue à alimenter la source, indépendamment des collectes normales ultérieures. Fermer un lecteur n’a aucun effet.

## Collecte

- `Collector.reserve` réutilise la tâche en vol par tag sur la boucle existante. Les demandeurs qui attendent le résultat passent par `asyncio.shield`. Les sauvegardes de profil, de progression et du journal restent celles de `Collector._run`. Les compteurs de l’administration attribuent les appels à leur origine effective, y compris `streaming`.
- Une fois le résultat traité, le prochain relevé du live est prévu 60 secondes plus tard. Le délai réseau et l’archivage peuvent donc espacer davantage deux départs. Une actualisation manuelle recale l’échéance. Le cycle normal des autres profils garde son intervalle configuré, 900 s par défaut. Les demandes automatiques pour le tag en live réutilisent un résultat Streaming de moins de 60 s. Une garde de cinq secondes évite les doubles clics et les départs immédiatement après un relevé.
- Profil et journal partagent la suspension des collectes de joueurs. Le plus grand Retry-After explicite est respecté, même au-delà du plafond de repli. Sans délai exploitable, repli croissant de 30, 60, 120, 240, 480 puis 900 secondes avec la configuration normale. Le délai est mesuré sur l’horloge monotone. Il ne concerne pas le service séparé des clubs. Aucune file de rattrapage.
- Les erreurs partielles n’effacent pas les valeurs précédentes du bilan. La date de dernier succès exige un résultat complet. Le Studio indique la suspension et les lacunes éventuelles. Les lectures du Studio et d’OBS ne démarrent aucune collecte.

## Calculs et événements

`app/stream_stats.py` parcourt la plage des clés primaires temporelles de `battles` pour ce joueur entre le début et la seconde observée. La date d’insertion n’intervient pas. Une partie sans heure exploitable reste exclue. Les parties hors catégories ne sont pas attribuées au live. La clé unique empêche les doubles comptes et le recalcul ordonné intègre les parties tardives sans rejouer les animations anciennes.

Les règles existantes distinguent les types soloRanked et teamRanked du type générique ranked. Le classement Survivant ne remplace jamais un résultat absent. Le taux de victoire divise les victoires par les seules décisions, arrondi à une décimale, ou reste indisponible faute de décision. Les égalités et inconnues interrompent la série de victoires confirmées. Les vues Trophées et Classé ont des compteurs distincts. Mixte, Objectif de victoires et bilan général additionnent ces deux catégories.

Chaque première mesure exploitable fournit sa référence. Une première valeur obtenue après un essai précédent ou au-delà d’une minute est signalée comme tardive. Changer les valeurs de départ et de cible de la barre ne touche pas à ces références. Un changement de rankedSeasonId conserve les deux valeurs brutes et retire le delta ELO. Une variation de profil porte la mention « entre relevés ». Seules les victoires et défaites identifiées proviennent directement d’une partie.

Les événements du modèle affiché reçoivent un numéro croissant par génération. Le serveur conserve au plus huit événements du dernier lot. Il retient le palier le plus élevé franchi sur un relevé. La source prend le curseur courant à son ouverture et ne joue ensuite que les nouveaux numéros. Elle garde quatre animations en attente au maximum, espacées de 2,25 s. Les plus anciennes peuvent être écartées lors d’une rafale. Les variations graphiques et la répétition d’un journal ne créent aucun événement. Un changement de cible seul actualise la progression sans célébration artificielle.

La source utilise le fragment et l’en-tête Bearer de phase 1, sans cookies. Elle reçoit uniquement la configuration utile, les champs sélectionnés et le curseur public dérivé de la génération. Elle ne reçoit ni clé privée de commande, ni compte, ni historique de session, ni erreurs techniques. Un 5xx conserve le dernier rendu, une révocation arrête le lecteur à la prochaine réponse de refus.

## Schéma SQLite approuvé

```sql
CREATE TABLE stream_sessions (
 id INTEGER PRIMARY KEY,
 account_id INTEGER NOT NULL REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
 player_tag TEXT NOT NULL,
 started_at INTEGER NOT NULL,
 expires_at INTEGER NOT NULL CHECK(expires_at > started_at AND expires_at <= started_at + 28800),
 ended_at INTEGER,
 reason TEXT,
 active INTEGER UNIQUE CHECK(active IS NULL OR active = 1),
 state_json TEXT NOT NULL,
 CHECK((active IS 1 AND ended_at IS NULL AND reason IS NULL) OR (active IS NULL AND ended_at IS NOT NULL AND ended_at BETWEEN started_at AND expires_at AND reason IS NOT NULL AND reason IN ('stop','expired','reset','interrupted','revoked','restored')))
);
CREATE INDEX stream_history ON stream_sessions(account_id, id DESC);
```

Secondes UTC. La colonne active unique autorise une ligne à 1 et plusieurs valeurs NULL pour les archives. La clé étrangère pointe vers le compte administrateur. L’index secondaire permet de relire son dernier bilan ou son historique. Le JSON contient les références, les valeurs, le bilan agrégé, les indicateurs de couverture, les horodatages et les événements récents. Les réglages restent dans stream_overlays. Les parties restent dans battles.

Budget indicatif de 2 à 20 Ko par live, soit 2 à 20 Mo pour mille sessions avant surcoût SQLite et hors archives de parties. La table et l’index sont créés à la première session. Les deux sont facultatifs ensemble pour les copies anciennes. Le validateur autonome vérifie leurs définitions en mode standard et en quarantaine. Une restauration conserve le bilan, clôture la ligne active avec le motif restored et neutralise les empreintes des liens OBS.
