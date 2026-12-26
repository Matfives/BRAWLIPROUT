# Conservation et sauvegardes · Procédure de revue

## Première livraison en simulation

Aucune tâche planifiée de purge ou de notification. Aucun traitement d’inactivité au démarrage. L’application initialise les repères approuvés et observe les suivis actuels. Garder `BRAWL_RETENTION_MODE` absent de Compose, des fichiers d’environnement, timers et tâches cron. La seule commande de recette sur l’installation, après autorisation de déploiement, est la simulation en lecture seule.

```bash
cd /home/ubuntu/BRAWLIPROUT
sudo docker compose -p brawliprout-prod -f compose.yaml -f compose.prod.yaml exec -T app python -m app.retention
```

Comparer à `/admin/retention`, réservé aux administrateurs et sans bouton destructif. Les compteurs agrégés peuvent se recouper. Le nombre de tags arrêtés ne mesure pas un nombre de lignes effaçables. Un compte éligible reste présent tant qu’aucune maintenance distincte n’est autorisée.

## Repères et règles

| Données | État du candidat |
|---|---|
| Compte actif | Jusqu’à suppression. Comptent la création avec ouverture de session, une authentification réussie, les rotations de session de sécurité, la réinitialisation confirmée et un changement effectif de profil principal. Les pages lues, sessions expirées, recherches de tiers, collectes, synchronisations OBS et dates de création historiques ne prouvent pas à elles seules l’activité durable |
| Inactivité | Anniversaire à 12 mois en UTC, 28 février pour un 29 février sans équivalent. Avertissement possible dès J−30. Suppression au plus tôt au maximum de l’anniversaire et de la confirmation d’envoi plus 30 jours entiers. Un envoi tardif décale l’échéance |
| Exclusions | Tous les administrateurs, les comptes avec session valide ou live actif, les dates absentes, non valides ou futures, l’absence d’email vérifié et les notifications incertaines bloquent la suppression. Les comptes existants dont l’âge est inconnu ne sont pas supprimés au titre de leur âge |
| Jeu | Protection tant qu’un autre profil principal, le tag historique ou un live le justifie. Après le dernier arrêt prouvé, attendre 24 mois et préserver les relevés eux-mêmes plus récents. Les favoris ne déclenchent pas le suivi. Aucune fin supposée pour une archive orpheline historique |
| Archives couvertes | Parties datées par leur archivage, trophées du joueur et des brawlers, prestige ancien et actuel, Classé selon la dernière observation. Dates inconnues protégées. Les instantanés de club, données imbriquées de tiers et éléments hors périmètre requièrent un examen distinct |
| Streaming | Historique clos depuis 12 mois, lots de 25 au maximum. Configuration OBS jusqu’à suppression du compte, sauf révocation du lien ou changement d’accès. Les quotas sur 24 h et leurs protections survivent à la suppression selon les règles existantes |
| Authentification | Sessions valables au plus 7 jours. Code 5 minutes, renvoi après 60 secondes, formulaires et contextes 15 minutes. Expiration logique et effacement physique ne coïncident pas nécessairement |
| Journaux | 30 jours visés pour les traces techniques ordinaires. Aucun changement de rotation système. Séparer preuves d’incident et traces de sécurité. Vérifier les obligations particulières et justifier tout écart avec les [recommandations de journalisation de la CNIL](https://www.cnil.fr/fr/securite-tracer-les-operations). Réduire les tags éventuellement présents dans les journaux de collecte et en limiter les accès |

Le [moteur](../../../app/retention.py) exige une option explicite et un mode identique fourni au processus ponctuel. Aucun mode d’écriture n’est nécessaire au lancement. Après validation séparée sur copie, `warn` traite au plus un avertissement, `accounts` un compte et ses relations en cascade, `history` 25 relevés et au plus 25 repères devenus inutiles, `streams` 25 sessions closes. Le rapport reste simulé en l’absence d’option. Ne pas automatiser les appels. Sur une grosse base, mesurer le temps de scan et la contention avant toute utilisation réelle. Les bornes d’écriture ne limitent pas toutes les lectures.

La réservation d’envoi est validée avant l’appel réseau. Les reprises internes utilisent la même clé Resend. Une livraison incertaine exige une revue et ne produit pas de deuxième envoi automatique. L’accusé de réception du prestataire ne garantit pas la lecture ni la livraison en boîte. Examiner rejets et incidents avant toute suppression. La reconnexion annule la réservation et le préavis dans la transaction de session, même si le message est en transit. La maintenance relit l’éligibilité après `BEGIN IMMEDIATE` et utilise la suppression existante. Si l’effacement a déjà été validé avant la connexion, la connexion ne peut pas ressusciter le compte.

## Schéma et points de non-retour

Les deux tables définies dans [sqlite_backup.py](../../../app/sqlite_backup.py) sont celles autorisées. `retention_accounts` associe au compte l’instant UTC, une référence aléatoire unique de préavis et sa confirmation, avec suppression en cascade. `retention_players` contient le tag et la fin observée du suivi, NULL si suivi observé. L’absence de ligne reste une date inconnue. Création groupée et transactionnelle au démarrage sur base de comptes, ou lors des actions concernées. Aucun remplissage rétroactif des dernières activités.

Le validateur accepte les anciennes bases sans les deux tables, refuse une présence partielle ou une définition modifiée. Une sauvegarde conserve les lignes. La préparation d’une copie restaurée vide les deux tables, également hors quarantaine, pour neutraliser les échéances périmées. Elle invalide les liens OBS et les sessions selon les protections existantes. La quarantaine neutralise aussi mots de passe, emails, administrateurs et suivis. Une restauration est une opération de reprise exceptionnelle.

**Retour après migration** · Revenir de préférence au domaine historique avec le même code et le même volume, sans 301 inverse. Conserver les deux validateurs à jour. Un validateur ancien peut refuser la quarantaine malgré une sauvegarde apparemment réussie. Une ancienne application peut ignorer les reconnexions, les retraits et les contrôles d’âge. En cas de retour forcé vers une version qui ne met plus à jour les repères, maintenir toute maintenance interdite. Faire rapprocher les activités et suivis manquants ou neutraliser les échéances douteuses sur copie avec décision explicite avant toute reprise. Ne pas enlever les tables, réinstaller un ancien validateur ou restaurer une base passée pour une simple bascule.

## Rotation confirmée par le titulaire

Voir le [registre actualisé](exploitation.md) pour les durées confirmées sur VPS et la règle des 30 jours sur PC.

Le [script](../../../scripts/brawliprout_backup.py) prévoit par défaut 7 jours en quotidien, 4 semaines en hebdomadaire et 14 jours en pré-déploiement. La rotation dépend du succès des contrôles et des passages du timer. Un lot invalide, une panne ou une copie manuelle peut rester plus longtemps. Les copies sur ordinateur ne sont pas régies par le timer Ubuntu. Documenter leurs dates et leur effacement séparément. Le titulaire confirme ces valeurs en production et le chiffrement age.

Sur Ubuntu, lors d’une intervention ultérieure autorisée, limiter la sortie aux valeurs non secrètes et vérifier les éventuelles surcharges. La présence d’un service externe ne prouve pas qu’il transfère des lots.

```bash
sudo systemctl list-timers --all 'brawliprout-*'
sudo systemctl list-unit-files 'brawliprout-*'
sudo grep -E '^BRAWL_BACKUP_(DAILY_DAYS|WEEKLY_WEEKS|PRE_DEPLOY_DAYS|AGE_ENABLED)=' /etc/brawliprout/backup.conf
sudo find /var/backups/brawliprout -maxdepth 4 -type f -name '*.age' -printf '%TY-%Tm-%Td %s %p\n' | sort
```

## Prérequis D · Contrôler une copie chiffrée extérieure au VPS

Après `snapshot` du [plan](../phase3/deploiement.md), utiliser le mécanisme de transfert privé existant vers le PC. Récupérer le répertoire horodaté entier contenant exactement le fichier `.sqlite3.gz.age` et son `.sha256`. Sur le VPS, relever séparément l’empreinte du fichier issu du lot identifié, avec `sudo sha256sum -- "$archive"` après contrôle manuel du chemin absolu dans le répertoire chiffré. La provenance du lot se vérifie indépendamment. Ne pas exporter la base ouverte, ni importer la clé privée sur le VPS.

Depuis le dépôt de reprise approuvé, sur un disque chiffré dans un dossier privé hors dépôt, après autorisation de manipuler cette copie uniquement. Le contrôle ci-dessous crée une nouvelle quarantaine sans import de volume. Sinon interrompre la livraison en attendant une preuve de reprise à jour.

```powershell
$python = '.\.venv\Scripts\python.exe'
$ageDir = Split-Path -Parent (Get-Command age.exe -ErrorAction Stop).Source
$env:PATH = "$ageDir;$env:PATH"
age --version
age-keygen --version
$archive = Read-Host 'Chemin du fichier chiffré approuvé'
$expected = Read-Host 'SHA-256 indépendant du fichier chiffré'
if ($expected -notmatch '^[a-fA-F0-9]{64}$' -or (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $expected) { throw 'Empreinte invalide' }
$vault = Read-Host 'Répertoire privé de reprise hors dépôt'
$identity = Read-Host 'Chemin de la clé age hors serveur'
$output = Join-Path $vault ('verification-' + [guid]::NewGuid().ToString('N'))
& $python -m scripts.brawliprout_backup recover $archive --identity $identity --output $output
if ($LASTEXITCODE) { throw 'Échec de reprise. Suspendre la bascule.' }
```

Si la commande est absente dans un autre terminal Windows, ouvrir une nouvelle session ou ajouter temporairement au PATH le dossier `age` du paquet WinGet `FiloSottile.age` déjà vérifié. Aucun téléchargement requis sur le poste testé. Contrôler les droits de la copie reconstruite, le schéma, les comptages métier et la neutralisation des accès selon le [guide](../../sauvegardes-chiffrees.md). Traiter la quarantaine comme sensible. Ne pas diffuser le rapport brut.

## Prérequis E · Même validateur aux deux endroits

À partir du SHA de main approuvé, après D et avant la première application de ce schéma, comparer les identifiants Git et les empreintes des fichiers. Sur Ubuntu dans le dépôt approuvé, dans la session du plan.

```bash
test "$(git rev-parse HEAD)" = "$release"
validator=/usr/local/libexec/brawliprout/app/sqlite_backup.py
git rev-parse HEAD:app/sqlite_backup.py
sudo install -o root -g root -m 0644 app/sqlite_backup.py "$validator"
sudo cmp app/sqlite_backup.py "$validator"
sudo sha256sum "$validator"
```

Sur le PC de reprise, utiliser une copie propre de la même révision. Si une copie autonome est employée, sélectionner uniquement son chemin préalablement vérifié.

```powershell
$approved = Read-Host 'SHA complet approuvé sur main'
if ($approved -notmatch '^[0-9a-f]{40}$' -or (git rev-parse HEAD) -ne $approved -or (git status --porcelain)) { throw 'Révision de reprise non validée' }
git rev-parse HEAD:app/sqlite_backup.py
& .\.venv\Scripts\python.exe -c "from app import sqlite_backup as v; print(v.__file__); assert set(v.RETENTION_TABLES)=={'retention_accounts','retention_players'}"
if ($LASTEXITCODE) { throw 'Validateur incorrect' }
$copy = Read-Host 'Fichier autonome de reprise si utilisé, sinon vide'
if ($copy) {
    Copy-Item -LiteralPath .\app\sqlite_backup.py -Destination $copy -ErrorAction Stop
    if ((Get-FileHash -LiteralPath $copy).Hash -ne (Get-FileHash .\app\sqlite_backup.py).Hash) { throw 'Copie différente' }
}
```

Comparer les deux identifiants Git du fichier. Sous Windows les fins de ligne peuvent différer, utiliser la comparaison des fichiers bruts uniquement à conversion identique. Valider en laboratoire une copie ancienne et une nouvelle. Après coexistence, refaire D sur le nouveau schéma avant toute activation SEO. Le chemin de reprise S3 du [plan général](../../plan-reprise-activite.md) ne s’applique que si cette infrastructure est confirmée.
