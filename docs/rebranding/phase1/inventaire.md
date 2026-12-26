# Inventaire des références historiques

Recherche insensible à la casse sur les fichiers texte suivis par Git. La recherche de `brawliprout` couvre le nom et les domaines. Le contrôle complémentaire des éléments séparés (`BRAWLI`, `PROUT`, `B!` et favicon) a identifié les anciens monogrammes. Les noms de chemins contenant le nom historique sont des scripts et unités d’exploitation. Les captures historiques restent des archives, sans réécriture des pixels. Aucune consultation des secrets locaux.

Le point de départ `992f9f1` compte 121 fichiers texte correspondants. Le commit applicatif `9e70bd2` en compte 87, avant le présent rapport et la mise à jour des documents généraux. Pour reproduire la liste de chaque colonne, exécuter `git grep -iIl brawliprout REV --` avec la révision indiquée.

- **Identité publique**. Gabarits et signatures remplacés. Les deux scripts graphiques de Streaming contrôlent désormais la nouvelle signature.
- **Identité et compatibilité**. Les textes changent. Les noms de cookies, contextes CSRF et la reconnaissance de l’ancien nom d’expéditeur doivent subsister.
- **Configuration et transition**. Ancien domaine autorisé, adresse d’envoi existante, dépôt, chemins et références à l’environnement actuel. Les exemples de nom affiché sont actualisés.
- **Infrastructure**. Préserver noms des volumes, outils, bases, tests locaux HTTPS, unités, chemins, messages techniques du validateur et procédures de reprise.
- **Compatibilité et tests**. Les tables et colonnes, identifiants internes, clé locale de préférence du catalogue, jeux d’essai, docstrings historiques et scénarios sur l’ancien hôte restent valables. Les assertions portant sur les textes sont actualisées.
- **Historique**. Documents datés, maquette hors production, notes et copie préexistante `tatus`. Aucun lien entre ces archives et les pages servies.

La colonne de droite indique la présence de la chaîne dans le fichier, indépendamment de la présence du fichier lui-même.

| Chemin | Catégorie | Avant | Après |
| --- | --- | --- | --- |
| `app/__init__.py` | Compatibilité et tests | oui | oui |
| `app/account_deletion.py` | Compatibilité et tests | oui | oui |
| `app/account_security.py` | Compatibilité et tests | oui | oui |
| `app/accounts.py` | Compatibilité et tests | oui | oui |
| `app/admin_access.py` | Compatibilité et tests | oui | oui |
| `app/admin_stats.py` | Compatibilité et tests | oui | oui |
| `app/clubs.py` | Compatibilité et tests | oui | oui |
| `app/email_verification.py` | Compatibilité et tests | oui | oui |
| `app/prestige_goals.py` | Compatibilité et tests | oui | oui |
| `app/settings_pages.py` | Compatibilité et tests | oui | oui |
| `app/skin_collection.py` | Compatibilité et tests | oui | oui |
| `app/static/roster.js` | Compatibilité et tests | oui | oui |
| `app/stream_admin.py` | Compatibilité et tests | oui | oui |
| `app/stream_policy.py` | Compatibilité et tests | oui | oui |
| `app/streaming.py` | Compatibilité et tests | oui | oui |
| `tests/brand-browser.cjs` | Compatibilité et tests | — | oui |
| `tests/test_account_deletion.py` | Compatibilité et tests | oui | oui |
| `tests/test_account_settings.py` | Compatibilité et tests | oui | oui |
| `tests/test_account_trophy_history.py` | Compatibilité et tests | oui | — |
| `tests/test_accounts.py` | Compatibilité et tests | oui | oui |
| `tests/test_admin_analytics.py` | Compatibilité et tests | oui | oui |
| `tests/test_admin_v2.py` | Compatibilité et tests | oui | oui |
| `tests/test_analytics_script.cjs` | Compatibilité et tests | oui | — |
| `tests/test_automated_backup.py` | Compatibilité et tests | oui | oui |
| `tests/test_backup_validation.py` | Compatibilité et tests | oui | oui |
| `tests/test_beta_storage.py` | Compatibilité et tests | oui | oui |
| `tests/test_brand.py` | Compatibilité et tests | — | oui |
| `tests/test_connected_devices.py` | Compatibilité et tests | oui | oui |
| `tests/test_email_verification.py` | Compatibilité et tests | oui | oui |
| `tests/test_encrypted_backup.py` | Compatibilité et tests | oui | oui |
| `tests/test_offsite_backup.py` | Compatibilité et tests | oui | oui |
| `tests/test_offsite_recovery.py` | Compatibilité et tests | oui | oui |
| `tests/test_password_reset.py` | Compatibilité et tests | oui | oui |
| `tests/test_registration_pages.py` | Compatibilité et tests | oui | oui |
| `tests/test_release_compatibility.py` | Compatibilité et tests | oui | oui |
| `tests/test_resend_email.py` | Compatibilité et tests | oui | oui |
| `tests/test_stream_engine.py` | Compatibilité et tests | oui | oui |
| `tests/test_stream_multi.py` | Compatibilité et tests | oui | oui |
| `tests/test_stream_release.py` | Compatibilité et tests | oui | oui |
| `.env.example` | Configuration et transition | oui | oui |
| `README.md` | Configuration et transition | oui | oui |
| `app/brand.py` | Configuration et transition | — | oui |
| `docs/statistiques-admin.md` | Configuration et transition | oui | oui |
| `PROJECT_CONTEXT.md` | Historique | oui | oui |
| `docs/streaming-v1/phase1/README.md` | Historique | oui | oui |
| `docs/streaming-v1/phase2/README.md` | Historique | oui | oui |
| `docs/streaming-v1/phase2/architecture.md` | Historique | oui | oui |
| `docs/streaming-v1/phase2/live_bridge.py` | Historique | oui | oui |
| `docs/streaming-v1/phase2/tests.md` | Historique | oui | oui |
| `docs/streaming-v1/phase3/sqlite.md` | Historique | oui | oui |
| `docs/streaming-v1/phase4/exploitation.md` | Historique | oui | oui |
| `docs/streaming-v1/phase4/performances.md` | Historique | oui | oui |
| `docs/ux-v2/README.md` | Historique | oui | oui |
| `docs/ux-v2/index.html` | Historique | oui | oui |
| `docs/ux-v2/phase2/README.md` | Historique | oui | oui |
| `docs/ux-v2/phase5/README.md` | Historique | oui | oui |
| `docs/ux-v2/phase5/publication.md` | Historique | oui | oui |
| `tatus` | Historique | oui | oui |
| `app/account_pages.py` | Identité et compatibilité | oui | oui |
| `app/resend_email.py` | Identité et compatibilité | oui | oui |
| `app/main.py` | Identité publique | oui | — |
| `app/static/analytics.js` | Identité publique | oui | — |
| `app/static/overlay.js` | Identité publique | oui | — |
| `app/static/weekly.js` | Identité publique | oui | — |
| `app/templates/account_deletion.html` | Identité publique | oui | — |
| `app/templates/account_form.html` | Identité publique | oui | — |
| `app/templates/account_settings.html` | Identité publique | oui | — |
| `app/templates/account_trophies.html` | Identité publique | oui | — |
| `app/templates/admin.html` | Identité publique | oui | — |
| `app/templates/admin_accounts.html` | Identité publique | oui | — |
| `app/templates/base.html` | Identité publique | oui | — |
| `app/templates/brawler_detail.html` | Identité publique | oui | — |
| `app/templates/brawler_unavailable.html` | Identité publique | oui | — |
| `app/templates/brawlers.html` | Identité publique | oui | — |
| `app/templates/clubs.html` | Identité publique | oui | — |
| `app/templates/dashboard.html` | Identité publique | oui | — |
| `app/templates/email/verification.html` | Identité publique | oui | — |
| `app/templates/email/verification.txt` | Identité publique | oui | — |
| `app/templates/email_code_form.html` | Identité publique | oui | — |
| `app/templates/goals.html` | Identité publique | oui | — |
| `app/templates/home.html` | Identité publique | oui | — |
| `app/templates/player_lookup.html` | Identité publique | oui | — |
| `app/templates/ranked.html` | Identité publique | oui | — |
| `app/templates/skins.html` | Identité publique | oui | — |
| `app/templates/streaming/discover.html` | Identité publique | oui | — |
| `app/templates/streaming/overlay.html` | Identité publique | oui | — |
| `app/templates/streaming/studio.html` | Identité publique | oui | — |
| `app/templates/trophy_maps.html` | Identité publique | oui | — |
| `app/templates/trophy_mode.html` | Identité publique | oui | — |
| `app/templates/trophy_modes.html` | Identité publique | oui | — |
| `app/templates/ux/components.html` | Identité publique | oui | — |
| `app/templates/ux/welcome.html` | Identité publique | oui | — |
| `app/templates/weekly.html` | Identité publique | oui | — |
| `docs/streaming-v1/phase1/browser.cjs` | Identité publique | oui | — |
| `docs/streaming-v1/phase3/browser.cjs` | Identité publique | oui | — |
| `app/sqlite_backup.py` | Infrastructure | oui | oui |
| `compose.recovery.yaml` | Infrastructure | oui | oui |
| `deploy/systemd/backup-offsite.conf` | Infrastructure | oui | oui |
| `deploy/systemd/backup.conf.example` | Infrastructure | oui | oui |
| `deploy/systemd/brawliprout-backup.timer` | Infrastructure | oui | oui |
| `deploy/systemd/brawliprout-backup@.service` | Infrastructure | oui | oui |
| `deploy/systemd/brawliprout-offsite.service` | Infrastructure | oui | oui |
| `deploy/systemd/brawliprout-offsite.timer` | Infrastructure | oui | oui |
| `deploy/systemd/offsite.conf.example` | Infrastructure | oui | oui |
| `docs/checklist-reprise.md` | Infrastructure | oui | oui |
| `docs/clubs.md` | Infrastructure | oui | oui |
| `docs/deploiement-oracle.md` | Infrastructure | oui | oui |
| `docs/deploiement-ovh.md` | Infrastructure | oui | oui |
| `docs/plan-reprise-activite.md` | Infrastructure | oui | oui |
| `docs/recaps.md` | Infrastructure | oui | oui |
| `docs/sauvegardes-chiffrees.md` | Infrastructure | oui | oui |
| `docs/sauvegardes-externalisees.md` | Infrastructure | oui | oui |
| `docs/sauvegardes-ovh.md` | Infrastructure | oui | oui |
| `scripts/backup_test_fixture.py` | Infrastructure | oui | oui |
| `scripts/brawliprout_backup.py` | Infrastructure | oui | oui |
| `scripts/brawliprout_offsite.py` | Infrastructure | oui | oui |
| `scripts/brawliprout_recovery.py` | Infrastructure | oui | oui |
| `scripts/check_backup_systemd.py` | Infrastructure | oui | oui |
| `scripts/check_disaster_recovery.py` | Infrastructure | oui | oui |
| `scripts/check_docker_beta.py` | Infrastructure | oui | oui |
| `scripts/check_docker_https.sh` | Infrastructure | oui | oui |
| `scripts/check_managed_backup.py` | Infrastructure | oui | oui |
| `scripts/https_test_fixture.py` | Infrastructure | oui | oui |
| `scripts/recovery_test_fixture.py` | Infrastructure | oui | oui |
