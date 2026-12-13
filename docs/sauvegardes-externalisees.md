# Externaliser les sauvegardes chiffrées

Le service de sauvegarde crée et vérifie le lot SQLite local, puis publie le lot `age`. Son conteneur auxiliaire reste sans réseau. Après un succès local, systemd déclenche un service S3 distinct. Un timer horaire relance aussi les lots manqués encore conservés sur le disque. [Sauvegarde locale](sauvegardes-ovh.md) · [Chiffrement et récupération](sauvegardes-chiffrees.md)

Le service S3 tourne sous un compte Unix dédié. Il voit uniquement la copie chiffrée, montée en lecture seule, et écrit ses reçus dans `/var/lib/brawliprout-offsite`. Les identifiants sont fournis par `LoadCredential`. FastAPI, Caddy et le conteneur de sauvegarde ne les reçoivent pas. L’identité privée `age` reste sur l’ordinateur de confiance. [Identifiants systemd](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html#Credentials)

## Choisir et vérifier le fournisseur

Ce client exige HTTPS avec certificat vérifié, la signature S3 v4, l’adressage du bucket dans le chemin de l’URL, un `PutObject` conditionnel avec `If-None-Match: *` et le retour du SHA-256 validé par le stockage. Il fait un PUT unique par fichier, dans la limite de 5 Go par objet. Un rejet de ces fonctions ou un succès sans le SHA-256 attendu laisse le transfert non confirmé. [Contrôles de PutObject](https://docs.aws.amazon.com/AmazonS3/latest/API/API_PutObject.html)

1. Utilise un bucket privé dans un compte administré séparément du VPS. Active le blocage de l’accès public et, si disponible, la propriété des objets par le bucket avec ACL désactivées.
2. Crée une identité d’envoi dédiée qui peut uniquement créer des objets dans le préfixe Brawliprout. Fais imposer l’écriture conditionnelle par la politique du bucket, y compris si quelqu’un appelle l’API sans le script. Garde les droits de lecture, de liste, de suppression, d’administration et de contournement de la rétention hors de cette identité.
3. Crée une identité de restauration distincte, utilisée uniquement sur un ordinateur de confiance. Elle peut lister le préfixe et lire ses objets et leurs versions. L’administration du bucket, du versioning et de la rétention appartient à une troisième identité.
4. Valide ces permissions avec des objets fictifs dans un espace de test. Vérifie qu’un PUT conditionnel valide reçoit le SHA-256, qu’un SHA-256 volontairement erroné est rejeté, et qu’un deuxième PUT sur le même nom ainsi que les PUT non conditionnels sont refusés. Vérifie aussi les refus de liste, lecture, suppression, écriture hors préfixe, modification du bucket et raccourcissement de la rétention depuis l’identité d’envoi. Contrôle les versions et teste la lecture avec l’identité de restauration. [Écritures conditionnelles](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html) · [Contrôles côté bucket](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes-enforce.html)

### Exemples de politiques AWS S3

Adapte le bucket, le préfixe et l’ARN du rôle. L’API et les clés de condition des autres fournisseurs peuvent différer. Attache au rôle d’envoi cette permission, avec une limite de permissions équivalente si le fournisseur le permet. Exclue toute autre autorisation pour ce rôle.

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": "s3:PutObject",
    "Resource": [
      "arn:aws:s3:::brawliprout-exemple/brawliprout/*.sqlite3.gz.age",
      "arn:aws:s3:::brawliprout-exemple/brawliprout/*.sqlite3.gz.age.sha256"
    ],
    "Condition": {
      "Bool": {"aws:SecureTransport": "true"},
      "StringEquals": {"s3:if-none-match": "*"},
      "Null": {"s3:x-amz-copy-source": "true"}
    }
  }]
}
```

Cette politique du bucket impose aussi le refus côté stockage. Le premier refus couvre les actions de gestion, de lecture et de suppression du rôle d’envoi. Le second refuse les PUT du rôle dépourvus de la condition attendue. Le dernier impose TLS au bucket.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "RestrictSenderToPut",
      "Effect": "Deny",
      "Principal": {"AWS": "arn:aws:iam::111122223333:role/BrawliproutUpload"},
      "NotAction": "s3:PutObject",
      "Resource": ["arn:aws:s3:::brawliprout-exemple", "arn:aws:s3:::brawliprout-exemple/*"]
    },
    {
      "Sid": "RequireConditionalCreate",
      "Effect": "Deny",
      "Principal": {"AWS": "arn:aws:iam::111122223333:role/BrawliproutUpload"},
      "Action": "s3:PutObject",
      "Resource": "arn:aws:s3:::brawliprout-exemple/*",
      "Condition": {"StringNotEqualsIfExists": {"s3:if-none-match": "*"}}
    },
    {
      "Sid": "DenyNonTLS",
      "Effect": "Deny",
      "Principal": "*",
      "Action": "s3:*",
      "Resource": ["arn:aws:s3:::brawliprout-exemple", "arn:aws:s3:::brawliprout-exemple/*"],
      "Condition": {"Bool": {"aws:SecureTransport": "false"}}
    }
  ]
}
```

Pour le rôle de restauration, autorise `s3:ListBucket` et si nécessaire `s3:ListBucketVersions` sur le bucket, avec une condition `s3:prefix` limitée à `brawliprout/*`. Restreins `s3:GetObject` et `s3:GetObjectVersion` aux objets sous ce même préfixe. Si le fournisseur ajoute du chiffrement avec une clé d’administration, valide séparément ses permissions et la disponibilité de cette clé pendant une reprise. [Clés de condition S3](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazons3.html)

### Rétention et coût

Active le versioning et, si le fournisseur le propose, **Object Lock** avec une rétention par défaut qui couvre les deux fichiers de chaque lot. Sur AWS, la conformité protège les versions verrouillées pendant leur durée de rétention. Le mode gouvernance autorise des dérogations aux identités qui en ont le droit. Le versioning seul garde des versions mais permet à une identité autorisée de les supprimer. Vérifie l’effet des marqueurs de suppression et des règles de cycle de vie chez le fournisseur. [Object Lock](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html) · [Cycle de vie des versions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/intro-lifecycle-rules.html)

Fixe la rétention distante depuis le compte d’administration, par catégorie `daily`, `weekly` et `pre-deploy`. Fais expirer ensemble les deux fichiers d’un lot et prévois le traitement des anciennes versions après la durée protégée. La rétention locale continue de s’appliquer aux lots en attente. Un incident réseau plus long que cette fenêtre peut faire expirer un lot avant son envoi. Surveille les échecs et l’âge du dernier lot vérifié depuis l’extérieur.

Une identité d’écriture compromise peut créer de nouveaux objets, générer des frais et consommer de l’espace, y compris sous Object Lock. Utilise un bucket séparé, des plafonds de requêtes ou de volume lorsque disponibles, des alertes de coût et une possibilité de couper rapidement l’identité d’envoi. Les budgets peuvent alerter après le début de la dépense. [Délais des alertes budgétaires AWS](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html)

## Installer les services sur un serveur de confiance

Procède après la validation du fournisseur et de ses politiques. Le service reste désactivé tant que `BRAWL_OFFSITE_ENABLED=0`. Depuis le dépôt sur Ubuntu, installe d’abord les [scripts de sauvegarde locale](sauvegardes-ovh.md#installer-sur-ubuntu).

```bash
sudo apt install python3-venv
getent passwd brawliprout-offsite >/dev/null ||
    sudo useradd --system --user-group --home-dir /nonexistent --shell /usr/sbin/nologin brawliprout-offsite
sudo install -o root -g root -m 0755 scripts/brawliprout_offsite.py /usr/local/libexec/brawliprout/
sudo python3 -m venv /usr/local/libexec/brawliprout/offsite-venv
sudo /usr/local/libexec/brawliprout/offsite-venv/bin/python -m pip install -r requirements-offsite.txt
sudo install -o root -g root -m 0644 deploy/systemd/brawliprout-offsite.service deploy/systemd/brawliprout-offsite.timer /etc/systemd/system/
sudo install -d -o root -g root -m 0755 /etc/systemd/system/brawliprout-backup@.service.d
sudo install -o root -g root -m 0644 deploy/systemd/backup-offsite.conf /etc/systemd/system/brawliprout-backup@.service.d/50-offsite.conf
if ! sudo test -e /etc/brawliprout/offsite.conf; then
    sudo install -o root -g root -m 0600 deploy/systemd/offsite.conf.example /etc/brawliprout/offsite.conf
fi
```

Dans `/etc/brawliprout/backup.conf`, configure la clé **publique** `age` et ajoute `BRAWL_BACKUP_AGE_READER_GROUP=brawliprout-offsite`. Le prochain chiffrement rend lisibles les lots chiffrés valides encore présents pour ce groupe. Le dossier parent et les copies locales gzip gardent leurs permissions privées. Si tu as modifié `BRAWL_BACKUP_ROOT`, ajuste aussi le bind en lecture seule de l’unité d’envoi. Monte uniquement le sous-dossier `encrypted`.

Renseigne `/etc/brawliprout/offsite.conf` avec `sudoedit`.

| Variable | Valeur |
|---|---|
| `BRAWL_OFFSITE_ENABLED` | `0` par défaut. Passe à `1` après validation. |
| `BRAWL_OFFSITE_ENDPOINT` | Origine HTTPS du service, sans identifiants, chemin, requête ni fragment. |
| `BRAWL_OFFSITE_REGION` et `BRAWL_OFFSITE_BUCKET` | Région de signature et bucket dédiés. |
| `BRAWL_OFFSITE_PREFIX` | Préfixe `brawliprout` par défaut, à faire correspondre aux politiques. |
| `BRAWL_OFFSITE_CONNECT_TIMEOUT` et `BRAWL_OFFSITE_READ_TIMEOUT` | Délais réseau, 5 s et 60 s par défaut. |
| `BRAWL_OFFSITE_MAX_ATTEMPTS` | 4 au total par objet par défaut, entre 1 et 8. |
| `BRAWL_OFFSITE_CA_FILE` | Vide pour les autorités système. Chemin absolu vers un fichier d’autorités protégé pour une PKI privée. La vérification TLS reste active. |

Crée un fichier d’identifiants hors du dépôt, avec propriétaire `root` et droits `0600`. Utilise `sudoedit` pour saisir les valeurs. Le fichier contient les deux champs JSON `access_key_id` et `secret_access_key`, avec `session_token` si le fournisseur délivre des identifiants temporaires. Garde ce fichier hors des sauvegardes et du `.env` applicatif.

```bash
if ! sudo test -e /etc/brawliprout/offsite-credentials.json; then
    sudo install -o root -g root -m 0600 /dev/null /etc/brawliprout/offsite-credentials.json
fi
sudoedit /etc/brawliprout/offsite-credentials.json
sudo systemctl edit brawliprout-offsite.service
```

Dans la surcharge systemd, ajoute ce bloc. Sur un serveur où les identifiants chiffrés systemd sont déjà gérés, tu peux fournir le même identifiant logique avec `LoadCredentialEncrypted`.

```ini
[Service]
LoadCredential=s3.json:/etc/brawliprout/offsite-credentials.json
```

Après avoir activé la configuration, lance une sauvegarde et vérifie séparément le résultat de l’envoi.

```bash
sudo systemctl daemon-reload
sudo systemctl start brawliprout-backup@pre-deploy.service
sudo systemctl start brawliprout-offsite.service
sudo journalctl -u brawliprout-offsite.service -n 50 --no-pager
sudo systemctl enable --now brawliprout-offsite.timer
```

## Lire le résultat et reprendre un transfert

Une clé d’objet contient le préfixe, la catégorie, l’horodatage, le SHA-256 de l’archive et son nom. Le service envoie l’archive puis le fichier d’empreinte. Chaque accusé de réception HTTP 200 avec le SHA-256 exact donne lieu à un reçu local. Un lot est confirmé lorsque les deux objets ont un reçu. Lors d’une reprise, le service saute les objets déjà confirmés et reprend les autres. L’ETag et la présence d’un objet sous le bon nom ne constituent pas une vérification d’intégrité.

Le service relance les erreurs réseau, timeouts, conflits transitoires, réponses 429 et erreurs serveur éligibles avec un délai exponentiel borné. Lorsqu’une réponse est perdue, un nouvel essai peut recevoir `412` alors que le premier PUT a abouti. Sans reçu, le résultat reste non confirmé. Utilise l’identité de restauration depuis la machine de confiance pour contrôler l’objet et son empreinte. Si le second objet manque, le compte d’administration peut compléter le lot depuis un fichier dont les octets ont été contrôlés, par écriture conditionnelle. Garde la preuve externe séparément du reçu local. Les tentatives ultérieures du service restent prudentes face à un `412` sans reçu. [Sémantique du code 412](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html)

| Code | Signification |
|---|---|
| `0` | Service désactivé, aucun lot local disponible ou lots lus confirmés. Le journal distingue ces cas. |
| `2`, `65` | Configuration refusée ou lot local illisible, inattendu ou corrompu. |
| `69` | Échec réseau, TLS, autorisation, bucket ou capacités d’écriture du fournisseur. |
| `73`, `75` | Espace local insuffisant ou autre envoi en cours. |
| `76` | Objet déjà présent sans reçu ou SHA-256 distant non confirmé. |
| `130` | Envoi interrompu. Il sera repris lors d’un prochain passage. |

Les erreurs conservent les copies locales dans leur fenêtre de rétention. Une réussite de l’unité de sauvegarde indique uniquement un succès local. Le total de lots confirmés par l’unité S3 repose sur ses reçus. Un contrôle indépendant reste nécessaire pour établir la présence actuelle des objets chez le fournisseur.

## Vérification indépendante, rotation et incident

Sur l’ordinateur de confiance, liste les objets avec l’identité de restauration et télécharge les deux fichiers d’un lot sous leur nom d’origine, dans un répertoire privé portant l’horodatage du lot. Fais correspondre le SHA-256 de l’archive au fichier `.sha256` et à la clé distante. Contrôle la version et la date de rétention chez le fournisseur. Lance ensuite `recover` avec la clé `age` hors ligne pour vérifier le déchiffrement et SQLite. [Vérifier et récupérer un lot chiffré](sauvegardes-chiffrees.md#récupérer-après-la-perte-du-vps)

Pour changer les identifiants d’envoi, crée un remplacement avec la même politique, mets à jour le fichier privé puis contrôle un nouveau lot fictif avant de révoquer l’ancien. Les reçus sont associés au stockage et aux clés d’objet. Conserve-les si le bucket et le point d’accès restent identiques. Les clés `age` suivent leur propre rotation.

En cas de compromission du VPS, révoque immédiatement l’identité d’envoi depuis le compte d’administration. Protège les journaux côté stockage et les versions antérieures à l’incident. Contrôle depuis l’ordinateur de confiance la dernière copie exploitable, ses versions et ses empreintes, puis déchiffre-la en quarantaine. Un attaquant qui contrôle le VPS peut lire ses copies locales, falsifier ses reçus ou déposer du contenu sous un nom autorisé. L’identité d’envoi reste limitée par les politiques du stockage. Vérifie le format et la provenance des copies depuis un système distinct et installe les nouveaux identifiants sur un serveur sain.

## Portée de la validation

Le simulateur HTTPS vérifie les requêtes réelles du SDK, le certificat, les écritures conditionnelles, la confirmation SHA-256 et la reprise avec reçus. Les erreurs S3 et réseau sont aussi injectées dans les tests pour couvrir les limites et les codes de sortie. Les tests utilisent uniquement des clés et des données fictives.

Sous Ubuntu, avec `age`, `openssl` et `python3-venv` installés, lance ces contrôles depuis le dépôt. Le job de validation des sauvegardes sur GitHub Actions utilise le même simulateur.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q tests/test_offsite_backup.py
python3 -m scripts.check_backup_systemd
```

Le fournisseur reste à choisir. Ses politiques effectives, Object Lock, la rétention, les plafonds de facturation et le contrôle indépendant des versions doivent être validés sur un bucket de test avant activation. La procédure complète de reprise après disparition du VPS viendra au sprint suivant.
