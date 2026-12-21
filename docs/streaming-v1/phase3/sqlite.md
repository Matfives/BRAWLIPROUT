# SQLite · Schéma approuvé et reprise

Le stockage demeure dans la base principale. Le contrat SQL partagé par la migration et l’outil autonome de reprise est `STREAM_OBJECTS` dans `app/sqlite_backup.py`. Les horaires sont des secondes UTC. Le paramétrage initial crée une ligne d’identifiant 1 avec un sel aléatoire de 32 octets. Les définitions suivantes ont été approuvées avant implémentation.

```sql
CREATE TABLE stream_sessions (
 id INTEGER PRIMARY KEY,
 account_id INTEGER NOT NULL REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
 player_tag TEXT NOT NULL,
 started_at INTEGER NOT NULL,
 expires_at INTEGER NOT NULL CHECK(expires_at > started_at AND expires_at <= started_at + 28800),
 ended_at INTEGER,
 reason TEXT,
 active INTEGER CHECK(active IS NULL OR active = 1),
 state_json TEXT NOT NULL,
 CHECK((active IS 1 AND ended_at IS NULL AND reason IS NULL) OR (active IS NULL AND ended_at IS NOT NULL AND ended_at BETWEEN started_at AND expires_at AND reason IS NOT NULL AND reason IN ('stop','expired','reset','interrupted','revoked','restored')))
);
CREATE INDEX stream_history ON stream_sessions(account_id, id DESC);
CREATE UNIQUE INDEX stream_active_account ON stream_sessions(account_id) WHERE active=1;
CREATE UNIQUE INDEX stream_active_tag ON stream_sessions(player_tag) WHERE active=1;
CREATE INDEX stream_tag_time ON stream_sessions(player_tag, started_at);
CREATE TABLE stream_settings (
 id INTEGER PRIMARY KEY CHECK(id=1),
 mode TEXT NOT NULL DEFAULT 'admin' CHECK(mode IN ('off','admin','beta','verified')),
 capacity INTEGER NOT NULL DEFAULT 10 CHECK(capacity BETWEEN 1 AND 50),
 hours INTEGER NOT NULL DEFAULT 8 CHECK(hours IN (2,4,6,8)),
 interval_s INTEGER NOT NULL DEFAULT 60 CHECK(interval_s IN (60,90,120)),
 salt BLOB NOT NULL CHECK(length(salt)=32)
);
CREATE TABLE stream_access (
 account_id INTEGER PRIMARY KEY REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
 beta INTEGER NOT NULL DEFAULT 0 CHECK(beta IN (0,1)),
 suspended INTEGER NOT NULL DEFAULT 0 CHECK(suspended IN (0,1))
);
CREATE TABLE stream_quota (
 identity_hash BLOB NOT NULL CHECK(length(identity_hash)=32),
 started_at INTEGER NOT NULL,
 ended_at INTEGER NOT NULL CHECK(ended_at BETWEEN started_at AND started_at+28800)
);
CREATE INDEX stream_quota_end ON stream_quota(ended_at);
```

## Préparation et transaction

Avant toute mise en service, sauvegarder la base, contrôler son intégrité et répéter la migration sur une copie. Conserver la sauvegarde originale intacte. Aucune commande de production n’a été exécutée.

1. `stream_version` reconnaît les bases sans Streaming, la paire historique table et index de phase 2 ou l’ensemble cohérent de phase 3. Une structure partielle ou une définition d’index différente est refusée. La table de configuration de phase 1 conserve son contrat indépendant.
2. Au démarrage, `recover` prépare la base existante si la table des sessions est présente. Sur les bases plus anciennes, la première écriture Streaming crée les objets. Toute migration requiert une transaction avec clés étrangères actives et `BEGIN IMMEDIATE`.
3. Sur une base de phase 2, clôturer comme interrompu tout live résiduel, renommer la table en stream_sessions_v2, retirer son index nommé, créer les objets approuvés puis recopier toutes les colonnes, identifiants inclus.
4. Comparer les lignes avec EXCEPT dans les deux sens et vérifier les relations par foreign_key_check. Les clés primaires excluent les doublons. Supprimer la table temporaire seulement ensuite et contrôler de nouveau les définitions. Toute exception annule la transaction, renommage et index compris.
5. Les index uniques partiels ne s’appliquent qu’aux lignes actives. Le service vérifie également la capacité dans la transaction avant insertion. Le décompte de durée porte sur les sessions du compte et du tag en plus des intervalles pseudonymisés issus de suppressions.

## Sauvegarde et restauration

La sauvegarde SQLite globale inclut les objets sans changement du format de lot, de clé ni de service de chiffrement ou d’externalisation. Le validateur standard et celui de quarantaine contrôlent la même liste d’objets Streaming. Les protections contre les structures inattendues de la quarantaine restent actives.

Sur la copie restaurée, les sessions actives sont closes avec le motif restored et les empreintes des liens OBS sont mises à NULL. Préférences et bilans restent disponibles. La quarantaine applique en plus la neutralisation habituelle des comptes et droits. Les intervalles de quota encore utiles restent en base avec leur sel. Les intervalles déjà échus sont purgés. Aucune collecte accélérée ne reprend au démarrage.

Une copie ancienne ignore les sessions et suppressions postérieures à sa date. Elle peut aussi contenir une session qui avait finalement été arrêtée plus tôt. Le calcul à la reprise borne sa durée à son échéance et peut donc la surestimer. Vérifier la date de la copie et le mode restauré avant de rouvrir le service. En cas de doute, garder le Studio désactivé pendant une fenêtre complète de 24 h. Les anciens liens doivent être régénérés.

## Avant un déploiement ultérieur approuvé

Actualiser **sur le VPS et sur le poste de reprise** le validateur depuis la même révision que l’application. Conserver sa version compatible même en cas de retour à une ancienne image. La commande prévue côté VPS, non exécutée ici, est la suivante.

```sh
sudo install -o root -g root -m 0644 app/sqlite_backup.py /usr/local/libexec/brawliprout/app/sqlite_backup.py
```

Vérifier sur une restauration isolée le nombre de bilans et la présence des index, puis l’absence de toute ligne active et de toute empreinte OBS utilisable. Ne pas lancer le moteur de phase 2 sur des données multi-streamers. Revenir au besoin à une sauvegarde compatible, en tenant compte des écritures intervenues entre-temps. Voir la [procédure existante](../../sauvegardes-ovh.md).
