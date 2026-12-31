# Proposition de compatibilité à valider avant modification

La copie SQLite complète inclut déjà les relevés. La quarantaine de dev rejette cependant toute table inconnue. Proposition limitée à app/sqlite_backup.py : reconnaître deux tables facultatives, club_rank_runs (zone, instant UTC, état) et club_rank_points (tag, zone, instant, position, trophées), contrôler leurs définitions exactes et refuser un schéma partiel. Aucun changement de format, de scripts, de chiffrement, de planification ni de purge. Les anciennes archives sans ces tables restent valides.

Tester copie, restauration en quarantaine, conservation des points, rejet d’une colonne ajoutée et lecture des archives antérieures. Laisser la collecte éteinte en restauration. En retour arrière, arrêter la collecte et conserver la base entière. Pour restaurer une copie contenant les nouvelles tables, utiliser les outils V1.1 avant de relancer dev. Ne pas supprimer les tables pour contourner le contrôle.
