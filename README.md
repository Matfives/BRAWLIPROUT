# BSTracker

**Joue. Analyse. Progresse.** Tracker gratuit et indépendant. [Identité, configuration et transition de domaine](docs/rebranding/phase1/README.md).

[Esport V1.1 · Guide, permissions, supervision et reprise](docs/esport-v1.md) · [Esport V1.2 · Coach Center et attribution des parties](docs/esport-v1.2.md) · [Esport V1.3 · Conseils, bêta privée et qualification](docs/esport-v1.3/README.md) · [Esport V1.4 · Coach Center visuel et recette](docs/esport-v1.4/README.md)

[Sprint Product UX V2](docs/product-ux-v2/README.md) · [Comparaison visuelle](docs/product-ux-v2/galerie.html)

[Ranked V3 · analyse compétitive, limites et captures](docs/ranked-v3/README.md) · Désactivé par défaut (`BRAWL_RANKED_V3_ENABLED=0`).

[Community Meta V1.1 · rotations, Meta Score et validation](docs/community-meta-v1.1/README.md) · [Méthode V1](docs/community-meta-v1/README.md) · Désactivé par défaut (`BRAWL_COMMUNITY_META_ENABLED=0`).

Avec un profil principal, le logo et une connexion sans autre destination ouvrent le tableau de bord. **Recherche** conserve l’accès à l’accueil, aux favoris et aux fiches publiques. La progression se lit sur les dates réelles des relevés. La référence est le dernier total complet à la limite choisie ou avant, sinon le premier disponible sur la période.

Tracker personnel Brawl Stars en **Python / FastAPI**, avec une page HTML/CSS en français.
À l’adresse **http://127.0.0.1:8000/**, recherche un joueur par tag pour consulter son profil et ses brawlers. Pour suivre ta progression, connecte-toi puis clique sur **Activer le suivi automatique** sur ta fiche. Retrouve tes trophées, ton historique et tes cinq dernières parties dans **Tableau de bord**.

Chaque partie présente sa date et son heure, son mode, sa carte, ton brawler, le résultat
et le classement valide en Showdown, et la variation de trophées si l’API la fournit.
Le serveur récupère le profil et l’historique auprès de l’API officielle. Il collecte les profils principaux des comptes et le tag historique éventuel dès le démarrage, puis à intervalle régulier.
Le bouton **Actualiser** permet de demander une collecte à tout moment.
Les heures sont converties en **Europe/Paris**, avec le changement d’heure été/hiver.

## Installation sous Windows (PowerShell)

Prérequis : Python **3.11 ou plus récent**, avec le lanceur `py`, et une connexion Internet.
Ouvre le dossier `BRAWLIPROUT` dans VS Code et exécute ces commandes dans le terminal PowerShell, à la racine du dépôt.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath .env.example -Destination .env
}
```

Le bloc crée `.env` à partir de `.env.example` seulement si `.env` n’existe pas.
Les commandes utilisent directement le Python de `.venv`.
Si `py` n’est pas disponible, utilise `python -m venv .venv` pour créer l’environnement.

Ouvre ensuite `.env` dans VS Code, ou avec cette commande :

```powershell
notepad .env
```

Renseigne ton jeton dans `.env`. Ajoute ton tag si tu utilises aussi l’espace local historique.

```dotenv
BRAWL_API_TOKEN=
BRAWL_PLAYER_TAG=
BRAWL_COLLECT_INTERVAL_SECONDS=900
BRAWL_LOCAL_DASHBOARD_ENABLED=1
BRAWL_SECURE_COOKIES=0
```

- Crée un compte puis un jeton sur le [portail officiel Brawl Stars](https://developer.brawlstars.com/).
  Autorise **l’adresse IP publique de ta connexion Internet** dans les paramètres du jeton.
  `127.0.0.1` est l’adresse du site local ; ce n’est pas l’IP à autoriser auprès de Supercell.
  Si ton IP publique change ou si tu utilises un VPN, mets l’autorisation à jour.
- Colle uniquement le jeton dans `BRAWL_API_TOKEN`, sans le mot `Bearer`.
- Pour le suivi historique, copie ton **tag de joueur** depuis le jeu, avec ou sans `#`. `"#2ABC123"` et `2ABC123`
  sont acceptés, y compris en minuscules. Ce n’est ni ton pseudo ni un tag de club.
  Les guillemets autour d’un tag commençant par `#` évitent toute ambiguïté avec les commentaires `.env`.

Lance le site depuis la racine du dépôt :

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Ouvre **http://127.0.0.1:8000** dans ton navigateur. Pour arrêter le serveur, presse **Ctrl+C**
dans le terminal. Pour un prochain lancement, seule la commande `uvicorn` ci-dessus est nécessaire.
Si le port est déjà utilisé, arrête l’autre serveur avant de relancer cette commande.

## Rechercher un joueur

Sur l’accueil, saisis un **Tag Brawl Stars** avec ou sans `#`, puis clique sur **Rechercher**. Le lien du profil prend la forme `/joueurs/TAG`, avec le tag en majuscules. Ouvre **Ses brawlers** pour accéder à sa grille et à ses fiches. **Retour aux brawlers** conserve la recherche et le tri du joueur consulté. Le lien **Rechercher un joueur** te ramène au formulaire.

Le formulaire s’affiche sans configuration, même si l’API est indisponible. `BRAWL_API_TOKEN` suffit pour rechercher un joueur. Une consultation enregistre les parties et les relevés sous le tag consulté et réutilise pendant une minute le résultat de la collecte. Les statistiques du joueur consulté restent en lecture seule.

Depuis la fiche, **Ses modes** ouvre les cartes à trophées et leurs bilans, et **Son classé** ouvre le bilan, les coéquipiers et le journal paginé. Les liens conservent le tag et les filtres choisis. Tu peux les ouvrir dans une fenêtre privée, y compris pendant une panne de Supercell. Ces pages lisent SQLite et affichent un état vide si aucune entrée correspondante n’est archivée.

Le total du profil ouvre **Évolution des trophées** (`/joueurs/TAG/trophees`). Les séries du compte et de prestige utilisent les relevés SQLite du joueur consulté. Le changement de période ou de série conserve le tag et fonctionne sans compte BSTracker ni nouvel appel à Supercell.

## Comptes BSTracker et profil principal

1. Recherche ton tag Brawl Stars sur l’accueil.
2. Sous la carte du joueur, sélectionne **Se connecter pour activer le suivi** ou **Créer un compte gratuit**. Pour t’inscrire, demande un code par email, puis renseigne le code, ton pseudo et un mot de passe d’au moins 12 caractères. Le site conserve le tag pendant la connexion et la vérification email, y compris si tu redemandes le code.
3. De retour sur la fiche, vérifie le tag et clique sur **Activer le suivi automatique**. Ce choix définit ton profil principal. Tu peux te déconnecter et fermer le site.
4. Ouvre le menu de compte avec l’initiale de ton pseudo, puis **Tableau de bord** (`/tableau-de-bord`). Sans profil principal, tu peux y rechercher directement ton tag. Sinon, **Mes brawlers**, **Modes**, **Classé** et **Évolution du compte** utilisent le joueur choisi.

Ton compte suit un seul profil. Pour en changer, ouvre la fiche du nouveau joueur, sélectionne **Remplacer mon profil principal**, vérifie les deux tags et clique sur **Confirmer le remplacement**. L’historique de l’ancien joueur reste disponible. Le formulaire signale séparément l’interruption d’un live et la révocation d’une source OBS quand elles s’appliquent. Si le profil, le live ou la source change pendant la confirmation, vérifie le nouveau choix sur la fiche.

Les matchs, les relevés et les skins observés dans le jeu sont partagés par tag dans `battles.sqlite3`. Chaque compte conserve ses propres objectifs et déclarations de skins pour chaque tag choisi. Les formulaires refusent une modification si le profil principal a changé depuis leur ouverture.

Les mots de passe sont hachés avec Argon2id. Les sessions durent sept jours et la déconnexion révoque la session du navigateur. Les formulaires de compte utilisent des jetons CSRF. Sur quinze minutes, la connexion accepte cinq tentatives par pseudo et vingt par adresse IP. [Bibliothèque argon2-cffi](https://argon2-cffi.readthedocs.io/en/stable/).

La configuration Compose HTTPS active les cookies Secure. Pour un lancement direct en HTTP sur `http://127.0.0.1:8000/`, conserve `BRAWL_SECURE_COOKIES=0`.

### Vérification email

L’inscription sur `/inscription` utilise `RegistrationEmailVerification`. Le premier envoi initialise le schéma SQLite. La migration ajoute les champs d’email aux comptes, un index unique pour les emails vérifiés et les tables de demandes, de quotas et de délai du fournisseur. Elle ajoute aussi l’expiration du contexte et le tag de retour aux demandes du sprint 14.1. Les comptes historiques continuent de se connecter avec leur pseudo et leur mot de passe.

`BRAWL_EMAIL_CODE_SECRET` doit contenir 32 octets aléatoires encodés en 64 caractères hexadécimaux. Utilise `secrets.token_hex(32)` pour générer cette clé, distincte de celle de Resend. Une clé absente ou invalide bloque la vérification. Une rotation invalide les codes en cours et laisse les quotas récents du nouveau format en place. Conserve la clé du sprint 14.1 au moins une heure après la mise à jour si des quotas de cet ancien format existent encore.

Les codes à six chiffres expirent après cinq minutes. SQLite stocke uniquement leur empreinte HMAC-SHA256. Le service autorise un envoi toutes les 60 secondes et, sur une heure glissante, cinq envois et cinq essais par email, ainsi que vingt envois et cinquante essais par IP. Une demande qui atteint le fournisseur reste comptée si l’envoi échoue. Le renvoi remplace le code dans le même contexte et conserve les compteurs. La comparaison ignore la casse après normalisation du domaine, en conservant les points et les suffixes `+` de l’adresse. [Normalisation avec email-validator](https://github.com/JoshData/python-email-validator)

`ResendEmailSender` implémente `EmailCodeSender`. Il envoie une version HTML et une version texte à un seul destinataire. Une erreur réseau ou HTTP 5xx déclenche une relance avec la même clé d’idempotence et le même contenu. Après une réponse 429, l’application conserve en SQLite le délai de reprise indiqué par Resend. [Envoi avec Resend](https://resend.com/docs/api-reference/emails/send-email) · [Clés d’idempotence](https://resend.com/docs/dashboard/emails/idempotency-keys) · [Limites de l’API Resend](https://resend.com/changelog/api-rate-limit)

Deux cookies temporaires HttpOnly et SameSite=Lax lient le formulaire à sa demande. Ils expirent après 15 minutes et sont supprimés à la connexion. Le serveur vérifie le CSRF à chaque action, même sans JavaScript. Le pseudo et le mot de passe sont fournis avec le code lors de la création atomique du compte et de sa session. La réponse à la demande de code est identique pour une adresse déjà vérifiée. [Vérification d’email et prévention de l’énumération](https://cheatsheetseries.owasp.org/cheatsheets/Email_Validation_and_Verification_Cheat_Sheet.html)

En production, Uvicorn accepte les en-têtes de proxy de l’adresse `BRAWL_CADDY_IP` sur le réseau privé de Compose. Son port reste privé et les cookies `Secure` sont forcés. Le conteneur ne journalise pas les URL d’accès. Les messages du collecteur restent disponibles. [En-têtes transmis par Caddy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy#defaults) · [Proxy et Uvicorn](https://uvicorn.dev/settings/#http)

Le réseau Compose utilise `172.31.240.0/28`, avec Caddy sur `172.31.240.2` et les adresses dynamiques dans `172.31.240.8/29`. Pour le personnaliser, règle ensemble `BRAWL_PROXY_SUBNET`, `BRAWL_PROXY_IP_RANGE` et `BRAWL_CADDY_IP` dans le `.env` de production. La plage dynamique doit rester dans le sous-réseau et exclure l’adresse de Caddy. [Attribution des adresses Docker Compose](https://docs.docker.com/reference/compose-file/networks/#ipam)

#### Tester une inscription avec Resend sous PowerShell

Depuis le dépôt, dans un terminal dédié avec les dépendances installées, lance Uvicorn sur le port 8002. Le test utilise une nouvelle base dans le dossier temporaire Windows et laisse la collecte Supercell désactivée. Utilise une clé Resend autorisée pour le domaine de l’adresse d’envoi.

```powershell
$env:BRAWL_EMAIL_PROVIDER = 'resend'
$env:BRAWL_EMAIL_FROM = 'BSTracker <noreply@mail.brawliprout.fr>'
$env:BRAWL_EMAIL_CODE_SECRET = .\.venv\Scripts\python.exe -c 'import secrets; print(secrets.token_hex(32))'
$env:BRAWL_DB_PATH = Join-Path $env:TEMP "brawliprout-inscription-$([guid]::NewGuid()).sqlite3"
$env:BRAWL_API_TOKEN = ' '
$env:BRAWL_PLAYER_TAG = ' '
$env:BRAWL_SECURE_COOKIES = '0'
$resendCredential = [pscredential]::new('resend', (Read-Host 'Clé API Resend' -AsSecureString))
try {
    $env:RESEND_API_KEY = $resendCredential.GetNetworkCredential().Password
    .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002 --no-proxy-headers
}
finally {
    $env:RESEND_API_KEY = $null
    $env:BRAWL_EMAIL_CODE_SECRET = $null
    $resendCredential = $null
}
```

Ouvre [l’inscription locale](http://127.0.0.1:8002/inscription), saisis une adresse que tu contrôles et clique sur **Recevoir mon code** pour déclencher l’envoi. Actualise la page avant de coller le code reçu. Termine l’inscription et vérifie que le tableau de bord s’ouvre. Ferme ce terminal après le test pour revenir à ta configuration habituelle.

#### Test manuel Resend sous PowerShell

Compose transmet `BRAWL_EMAIL_PROVIDER`, `BRAWL_EMAIL_FROM`, `RESEND_API_KEY` et `BRAWL_EMAIL_CODE_SECRET` à l’application. Pour le test manuel, utilise une clé d’envoi Resend autorisée pour le domaine vérifié `mail.brawliprout.fr`. [Clés d’envoi Resend](https://resend.com/docs/dashboard/api-keys/introduction)

Dans un terminal PowerShell dédié, depuis le dépôt, saisis la clé de façon masquée et choisis le destinataire. L’option `--send` autorise l’envoi réel d’un message portant la mention **Test** et un code fictif. La commande fonctionne indépendamment de la base SQLite et de la clé HMAC.

```powershell
$env:BRAWL_EMAIL_PROVIDER = 'resend'
$env:BRAWL_EMAIL_FROM = 'BSTracker <noreply@mail.brawliprout.fr>'
$resendCredential = [pscredential]::new('resend', (Read-Host 'Clé API Resend' -AsSecureString))
try {
    $env:RESEND_API_KEY = $resendCredential.GetNetworkCredential().Password
    .\.venv\Scripts\python.exe -m app.resend_email --to (Read-Host 'Ton adresse de test') --send
}
finally {
    $env:RESEND_API_KEY = $null
    $resendCredential = $null
}
```

### Récupération du mot de passe

Depuis **Se connecter**, ouvre **Mot de passe oublié ?** (`/mot-de-passe-oublie`). Toute demande pour une adresse valide affiche le même message. Après la réponse HTTP, une tâche recherche l’adresse vérifiée et envoie le code avec Resend si elle la trouve. Les comptes sans adresse vérifiée restent accessibles avec leur pseudo et leur mot de passe. [Récupération de mot de passe selon OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html) · [Tâches après la réponse dans Starlette](https://starlette.dev/background/)

Les demandes de récupération ont leurs propres cookies et leur propre usage `password_reset`. Elles partagent les quotas d’envoi et d’essai de l’inscription par adresse et par IP. La migration ajoute deux colonnes facultatives aux demandes pour lier le code au compte et à la version de son adresse vérifiée. Le code expire en cinq minutes et le renvoi dans le même navigateur invalide le précédent.

Après vérification, SQLite change le hash Argon2id, révoque les sessions du compte et désactive ses demandes de récupération dans la même transaction. Connecte-toi ensuite avec ton nouveau mot de passe. Une notification est envoyée après la mise à jour. Si aucun message n’arrive, attends que le bouton de renvoi soit disponible pour réessayer.

#### Tester la récupération sous PowerShell

Lance le site avec la base temporaire et les variables Resend de la section **Tester une inscription avec Resend sous PowerShell**. Crée un compte de test avec une adresse que tu contrôles et garde sa session ouverte. Dans une fenêtre privée, ouvre la récupération depuis le lien de la page de connexion. Si tu viens de créer le compte, attends 60 secondes après son dernier envoi.

```powershell
Start-Process 'http://127.0.0.1:8002/connexion'
.\.venv\Scripts\python.exe -m pytest -q tests/test_password_reset.py tests/test_resend_email.py
```

Dans la fenêtre privée, demande le code et termine la réinitialisation. Vérifie que le site te ramène à la connexion, que la session du premier navigateur est révoquée et que seul le nouveau mot de passe fonctionne. Contrôle la réception de la notification. Les tests pytest utilisent des expéditeurs simulés.

### Paramètres du compte

Ouvre **Paramètres** depuis le menu de compte. La page affiche le pseudo, le profil Brawl Stars principal et l’état de l’adresse email. Un compte historique peut ajouter une adresse après avoir confirmé son mot de passe et vérifié le code reçu.

Pour modifier une adresse vérifiée, confirme le mot de passe actuel et saisis le code de l’ancienne adresse. Demande ensuite le code de la nouvelle adresse et clique sur **Enregistrer** après l’avoir saisi. L’ancienne adresse reste active jusqu’à cette validation. Les codes expirent après cinq minutes, le renvoi est disponible après 60 secondes et la demande entière expire après 15 minutes. [Recommandations OWASP sur le changement d’adresse](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html#changing-a-users-registered-email-address)

Lors d’un ajout ou d’un remplacement d’adresse, ou d’un changement de mot de passe, SQLite révoque les demandes de récupération et renouvelle la session actuelle dans la même transaction. Les autres sessions sont fermées. Le changement de mot de passe annule aussi les vérifications d’adresse en cours. Les notifications prévues pour un remplacement d’adresse ou de mot de passe sont envoyées après la transaction. [Recommandations OWASP sur le renouvellement des sessions](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html#renew-the-session-id-after-any-privilege-level-change)

#### Tester les paramètres d’un ancien compte sous PowerShell

Depuis le dépôt, lance ce bloc dans un terminal dédié. Il crée un compte de test sans adresse et lui accorde les droits administrateur dans une base SQLite temporaire. Utilise une clé Resend d’envoi autorisée pour le domaine de l’expéditeur.

```powershell
$env:BRAWL_DB_PATH = Join-Path $env:TEMP "brawliprout-parametres-$([guid]::NewGuid()).sqlite3"
$env:BRAWL_API_TOKEN = ' '
$env:BRAWL_PLAYER_TAG = ' '
$env:BRAWL_SECURE_COOKIES = '0'
$env:BRAWL_EMAIL_PROVIDER = 'resend'
$env:BRAWL_EMAIL_FROM = 'BSTracker <noreply@mail.brawliprout.fr>'
$env:BRAWL_EMAIL_CODE_SECRET = .\.venv\Scripts\python.exe -c 'import secrets; print(secrets.token_hex(32))'

$legacyScript = @'
from getpass import getpass
from os import environ
from pathlib import Path

from app.accounts import create_account
from app.admin_access import set_admin

archive = Path(environ['BRAWL_DB_PATH'])
password = getpass('Mot de passe de test (12 caractères ou plus) ')
create_account(archive, 'HistoriqueTest', password)
set_admin(archive, 'HistoriqueTest', enabled=True)
'@
.\.venv\Scripts\python.exe -c $legacyScript
if ($LASTEXITCODE -ne 0) { throw 'La création du compte de test a échoué.' }

$resendCredential = [pscredential]::new('resend', (Read-Host 'Clé API Resend' -AsSecureString))
try {
    $env:RESEND_API_KEY = $resendCredential.GetNetworkCredential().Password
    .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002 --no-proxy-headers
}
finally {
    $env:RESEND_API_KEY = $null
    $env:BRAWL_EMAIL_CODE_SECRET = $null
    $resendCredential = $null
}
```

1. Connecte-toi comme `HistoriqueTest` sur [les paramètres locaux](http://127.0.0.1:8002/parametres). Vérifie que le menu affiche **Administration** et la carte **Adresse email non renseignée**.
2. Depuis **Ajouter une adresse email**, saisis une adresse que tu contrôles et le mot de passe de test. Vérifie le code reçu et contrôle le badge **Vérifiée** et l’accès à l’administration.
3. Ouvre une fenêtre privée et connecte-toi au même compte. Depuis le premier navigateur, change l’adresse en utilisant deux boîtes que tu contrôles. Attends 60 secondes après le dernier envoi à l’adresse actuelle si tu viens de l’ajouter. Confirme les deux codes, puis vérifie les notifications, l’accès depuis le premier navigateur et la fermeture de l’autre session.
4. Change le mot de passe. Réessaie de te connecter avec l’ancien puis avec le nouveau. Les comptes sans email peuvent aussi effectuer ce changement.

Pour lancer la suite avec des fournisseurs email simulés, exécute `.\.venv\Scripts\python.exe -m pytest -q`.

#### Appareils connectés et suppression du compte

Dans **Paramètres**, la session actuelle apparaît en premier. Les autres sont classées par dernière activité. Chaque accès depuis une session valide actualise cette date au plus toutes les cinq minutes, sans prolonger l’expiration de la session. Les anciennes sessions restent utilisables. Leur date de connexion et leur appareil peuvent être inconnus. Le navigateur et le système sont déduits de l’en-tête du navigateur et restent indicatifs. **Déconnecter tous les autres appareils** ouvre une confirmation.

Dans la **Zone de danger**, confirme ton mot de passe puis saisis `SUPPRIMER`. Si ton adresse est vérifiée, tu dois aussi saisir le code reçu par email. Le code expire après cinq minutes et peut être renvoyé après 60 secondes. Le parcours de suppression peut être annulé depuis cette page. Le dernier compte administrateur doit d’abord attribuer les droits à un autre compte.

La suppression retire le compte, ses sessions, son profil principal, ses favoris, ses objectifs personnels, ses déclarations de skins, ses éventuels droits administrateur et ses vérifications associées. Les statistiques partagées par tag, dont les parties, les relevés de trophées et les skins observés, restent disponibles. Les quotas de sécurité suivent leur durée de conservation habituelle. Le collecteur cesse de suivre le tag au cycle suivant si aucun autre compte ni la configuration historique ne le suit encore. Pour un compte avec une adresse vérifiée, une notification est envoyée après la suppression.

#### Tester les appareils et la suppression sous PowerShell

Depuis la racine du dépôt, lance ce bloc dans un terminal dédié. Il démarre le site avec une base temporaire, deux comptes administrateurs fictifs et une configuration vide. Choisis un mot de passe de test différent de tes mots de passe habituels.

```powershell
$env:BRAWL_DB_PATH = Join-Path $env:TEMP "brawliprout-appareils-$([guid]::NewGuid()).sqlite3"
$env:BRAWL_SECURE_COOKIES = '0'
$env:BRAWL_API_TOKEN = ' '
$env:BRAWL_PLAYER_TAG = ' '
$env:BRAWL_LOCAL_DASHBOARD_ENABLED = '0'
$env:BRAWL_UMAMI_WEBSITE_ID = ' '
$env:BRAWL_EMAIL_PROVIDER = ' '

$previewScript = @'
from getpass import getpass
from os import environ
from pathlib import Path

import uvicorn

from app import accounts, config
from app.admin_access import set_admin

archive = Path(environ['BRAWL_DB_PATH'])
config.ENV_FILE = archive.with_suffix('.env-de-test-absent')
password = getpass('Mot de passe fictif (12 caractères ou plus) ')
for username in ('DemoA', 'DemoB'):
    session = accounts.create_account(archive, username, password)
    accounts.save_primary_profile(archive, session, '#8JADE', 'Jade de test')
    set_admin(archive, username, enabled=True)
    accounts.end_session(archive, session)

uvicorn.run('app.main:app', host='127.0.0.1', port=8002, proxy_headers=False)
'@
.\.venv\Scripts\python.exe -c $previewScript
```

1. Connecte `DemoA` dans un navigateur et dans une fenêtre privée, puis ouvre [les paramètres de test](http://127.0.0.1:8002/parametres) dans les deux. Chaque fenêtre doit identifier sa propre **Session actuelle**. Essaie **Déconnecter**, puis recharge les paramètres dans la fenêtre privée.
2. Reconnecte la deuxième fenêtre et vérifie que **Annuler** préserve les deux sessions. Ouvre de nouveau **Déconnecter tous les autres appareils**, puis confirme. La première session reste ouverte et la seconde doit se reconnecter. Refais le parcours en désactivant JavaScript dans le navigateur.
3. Ouvre **Supprimer mon compte** pour `DemoA`. Essaie d’abord **Annuler**. Rouvre le formulaire, saisis le mot de passe fictif et `SUPPRIMER`, puis confirme. L’accueil confirme la suppression. Connecte ensuite `DemoB` et vérifie qu’il peut toujours utiliser les paramètres et que la suppression lui est bloquée en tant que dernier administrateur.
4. Pour vérifier le parcours avec email, exécute `.\.venv\Scripts\python.exe -m pytest -q tests/test_account_deletion.py tests/test_resend_email.py`. Les tests simulent l’envoi du code, les pannes et la notification finale.

## Mes favoris

Sur le profil public d’un joueur, clique sur **Ajouter aux favoris**. Si tu es déconnecté, connecte-toi puis confirme ton choix sur la fiche. Une fois le joueur ajouté, **Mes favoris** affiche son pseudo et son tag sous le formulaire de recherche de l’accueil. **Retirer des favoris** sur sa fiche supprime le raccourci.

Les favoris sont des raccourcis. Les ajouter ou les retirer ne change ni ton profil principal ni le suivi automatique. Ils sont enregistrés par compte dans `battles.sqlite3`, avec le pseudo observé à l’ajout. L’accueil les lit dans SQLite. Depuis **Recherche** → **Mes favoris**, le bouton **Retirer** supprime le raccourci sans ouvrir le profil. Le tableau de bord reste associé au profil principal.

## Vérifier sur le port 8001

Depuis la racine du dépôt, lance une instance avec l’espace local historique désactivé.

```powershell
$env:BRAWL_LOCAL_DASHBOARD_ENABLED = "0"
$env:BRAWL_PLAYER_TAG = " "
$env:BRAWL_SECURE_COOKIES = "0"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```

L’espace dans `BRAWL_PLAYER_TAG` désactive le suivi du tag historique pour ce lancement, y compris si `.env` contient déjà un tag. Le serveur suit les profils principaux enregistrés par les comptes.

Ouvre [l’accueil sur le port 8001](http://127.0.0.1:8001/). Utilise deux navigateurs ou une fenêtre privée pour tester deux comptes. Choisis des tags différents, puis visite le profil public de l’autre joueur et ouvre **Tableau de bord** depuis le menu. Vérifie que le tableau de bord retrouve ton tag principal. Avec un compte neuf, ouvre **Tableau de bord** pour vérifier l’invitation à choisir un joueur.

## Bêta locale avec Docker Compose

Pour un lancement direct avec Uvicorn, le site, les comptes et le collecteur partagent par défaut le fichier `battles.sqlite3` à la racine du dépôt. Le port utilisé ne change pas ce chemin. Pour choisir une autre base, règle `BRAWL_DB_PATH` dans `.env` ou dans l’environnement du processus et redémarre le serveur. Un chemin relatif part de la racine du dépôt.

Depuis la racine du dépôt, avec Docker en mode conteneurs Linux et Docker Compose, déclare ton jeton dans `.env` ou dans l’environnement de ton terminal. Compose le transmet à l’exécution. Le fichier `.env` et les bases locales sont exclus de la construction de l’image.

```shell
docker compose up -d --build
docker compose logs -f app
```

Le service démarre un seul processus Uvicorn et récupère son état dans le volume nommé `data`, à partir de `/data/battles.sqlite3`. Docker relance le service au démarrage du moteur si tu l’avais laissé tourner. Les comptes et l’archive de ce volume survivent à la recréation du conteneur. [Volumes Docker](https://docs.docker.com/engine/storage/volumes/) · [Politique de redémarrage](https://docs.docker.com/engine/containers/start-containers-automatically/)

Ouvre [le site sur 127.0.0.1:8001](http://127.0.0.1:8001/). Si ce port est occupé, règle `BRAWL_HTTP_PORT` sur un port libre, par exemple `$env:BRAWL_HTTP_PORT = "8002"` sous PowerShell, puis relance `docker compose up -d`. La configuration Compose ferme les routes `/local`.

Pour les essais en HTTP sur 127.0.0.1, utilise `BRAWL_SECURE_COOKIES=0`.

Pour mettre à jour le service depuis ta branche, reconstruis l’image en conservant le volume.

```shell
git pull --ff-only
docker compose build --pull
docker compose up -d
```

### Sauvegarder la base

Sur le VPS OVHcloud, le guide décrit le timer, les copies compressées et vérifiées, la sauvegarde pré-déploiement et la restauration vers un volume isolé. [Sauvegardes automatiques et restauration](docs/sauvegardes-ovh.md)

Les lots locaux validés peuvent aussi produire une copie chiffrée avec `age`. Cette option est désactivée par défaut. Le serveur utilise uniquement le destinataire public et la récupération en quarantaine se fait sur une machine de confiance. [Chiffrement et récupération des sauvegardes](docs/sauvegardes-chiffrees.md)

Un service distinct peut envoyer les lots chiffrés vers un stockage compatible S3. L’envoi est désactivé par défaut. Le guide décrit la configuration, les permissions à imposer chez le fournisseur et les contrôles des copies distantes. [Externalisation des sauvegardes](docs/sauvegardes-externalisees.md)

En cas de perte du serveur, utilise la machine de confiance pour récupérer et mettre en quarantaine un lot S3. Le guide couvre la reconstruction sur un serveur vierge et le contrôle HTTPS privé. [Plan de reprise](docs/plan-reprise-activite.md) · [Checklist d’urgence](docs/checklist-reprise.md)

La commande `app.sqlite_backup` prend un instantané cohérent avec l’API de sauvegarde SQLite pendant que le site tourne. Le fichier obtenu contient l’ensemble des données, dont les comptes, les favoris et les matchs. [API de sauvegarde SQLite dans Python](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.backup)

Les commandes placent l’instantané dans le volume `data` avant de le copier vers `backups/`. Après une copie réussie, elles retirent cet instantané du volume. Si la copie échoue, le message indique le chemin à reprendre avec `docker compose cp`, même après recréation du conteneur.

Sous PowerShell, depuis le dépôt.

```powershell
New-Item -ItemType Directory -Force ./backups -ErrorAction Stop | Out-Null
$backupName = "brawliprout-$(Get-Date -Format 'yyyyMMdd-HHmmss').sqlite3"
$pendingBackup = "/data/$backupName"
docker compose exec -T app python -m app.sqlite_backup /data/battles.sqlite3 $pendingBackup
if ($LASTEXITCODE -ne 0) { throw 'La création de la sauvegarde a échoué.' }
docker compose cp "app:$pendingBackup" "./backups/$backupName"
if ($LASTEXITCODE -ne 0) {
    throw "Copie échouée. Réessaie depuis app:$pendingBackup. La sauvegarde reste dans le volume data."
}
docker compose exec -T app rm '--' $pendingBackup
if ($LASTEXITCODE -ne 0) { throw "Copie réussie. Nettoyage à reprendre dans le conteneur pour $pendingBackup." }
```

Sous Linux, les mêmes commandes avec un nom daté s’écrivent ainsi.

```bash
(
    set -e
    umask 077
    mkdir -p ./backups
    backup_name="brawliprout-$(date -u +%Y%m%dT%H%M%SZ).sqlite3"
    pending_backup="/data/$backup_name"
    docker compose exec -T app python -m app.sqlite_backup /data/battles.sqlite3 "$pending_backup"
    if ! docker compose cp "app:$pending_backup" "./backups/$backup_name"; then
        printf 'Copie échouée. Réessaie depuis app:%s. La sauvegarde reste dans le volume data.\n' "$pending_backup" >&2
        exit 1
    fi
    docker compose exec -T app rm -- "$pending_backup"
)
```

### Restaurer sur un volume de test

Choisis un nouveau nom de projet Compose pour avoir un volume distinct. La copie refuse d’écraser une base existante. Dans un terminal PowerShell dédié, indique le nom de la sauvegarde et choisis un port libre. Le conteneur temporaire lit la sauvegarde protégée et donne la copie à l’utilisateur du service. Le jeton vide suspend les collectes dans le serveur de test.

```powershell
$backupName = "brawliprout-20261208-120000.sqlite3"
$backupPath = (Resolve-Path -LiteralPath "./backups/$backupName" -ErrorAction Stop).Path
$env:BRAWL_HTTP_PORT = "8003"
$env:BRAWL_API_TOKEN = " "
$env:BRAWL_SECURE_COOKIES = "0"
docker compose -p brawliprout-restauration run --rm --build --no-deps -T --user 0:0 -v "${backupPath}:/backup.sqlite3:ro" app sh -c 'python -m app.sqlite_backup /backup.sqlite3 /data/battles.sqlite3 && chown 10001:10001 /data/battles.sqlite3'
if ($LASTEXITCODE -eq 0) {
    docker compose -p brawliprout-restauration up -d
}
```

Sur [le site de restauration](http://127.0.0.1:8003/), reconnecte-toi et vérifie tes favoris. Depuis son tableau de bord, retrouve les parties archivées du profil principal. Arrête cette instance avec `docker compose -p brawliprout-restauration down`. Cette commande conserve son volume de test.

### Reproduire la validation Docker de la bêta

Depuis la racine du dépôt, lance le même contrôle que GitHub Actions avec Docker Compose en mode conteneurs Linux.

```powershell
py scripts/check_docker_beta.py
```

Sous Linux, utilise `python3 scripts/check_docker_beta.py`. Le script utilise deux projets isolés sur des ports attribués par Docker. Il vérifie l’accueil, la fermeture de `/local`, la connexion, le favori Jade et la partie fictive après recréation du conteneur, puis après sauvegarde et restauration. Il utilise un jeton Supercell vide et supprime ses projets et volumes à la fin, même si une vérification échoue.

Sur une machine Linux de test où les ports 80 et 443 sont libres, lance `bash scripts/check_docker_https.sh`. Le scénario vérifie le réseau par défaut puis un réseau personnalisé, les recréations séparées, le redémarrage, la conservation de SQLite et des certificats, les redirections HTTPS et les quotas de deux adresses clientes.

### Valider les sauvegardes automatiques sous Linux

Le workflow **Validation Docker de la bêta** exécute un job de sauvegarde indépendant sur les PR vers `dev` et `main`. Dans **Actions**, utilise **Run workflow** dès que `workflow_dispatch` est disponible sur la branche par défaut. Le job ne nécessite aucun secret et ne publie aucune sauvegarde. [Déclenchement manuel dans GitHub Actions](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch)

Depuis la racine du dépôt, sur une machine Ubuntu de test équipée de Docker Compose, lance ces deux commandes.

```bash
python3 -m scripts.check_backup_systemd
sudo python3 -m scripts.check_docker_beta --managed-backup --test-systemd
```

Avec les exécutables `age` et `age-keygen`, ajoute `--test-age` à la commande Docker pour tester le chiffrement et la récupération avec une clé fictive. Les tests Pytest qui utilisent les exécutables se lancent avec `python -m pytest -q tests/test_encrypted_backup.py`.

Le premier contrôle vérifie la syntaxe des unités et les échéances de 04 h à Paris. Le second crée ses propres données fictives, teste le flux gzip et les restaurations, puis démarre un timer temporaire si systemd tourne comme PID 1. Le guide indique comment lire les erreurs et quels contrôles restent à faire en préproduction. [Validation et restauration](docs/sauvegardes-ovh.md#validation-linux-et-github-actions)

## Déploiement HTTPS sur OVHcloud

Le parcours principal utilise un VPS-1 sous Ubuntu. Le guide couvre la connexion depuis Windows, la restauration et son contrôle via un tunnel SSH, puis le DNS et le démarrage HTTPS. GitHub Actions vérifie Caddy avec un certificat interne sur `brawliprout.localhost`. Pour une installation existante, suis la procédure de recréation du réseau qui conserve les volumes. [Guide OVHcloud](docs/deploiement-ovh.md) · [Migrer le réseau Docker](docs/deploiement-ovh.md#migrer-un-réseau-docker-existant)

Pour une VM Oracle, suis le [guide Oracle](docs/deploiement-oracle.md).

## Espace local historique

Avec `BRAWL_LOCAL_DASHBOARD_ENABLED=1`, l’adresse `/local/tableau-de-bord` ouvre l’espace historique du tag `BRAWL_PLAYER_TAG`. Tes anciens objectifs et déclarations de skins y restent accessibles et conservent leur rattachement au tag historique.

Avant un déploiement public, règle `BRAWL_LOCAL_DASHBOARD_ENABLED=0` dans `.env` pour fermer les routes `/local`. Le tableau de bord des comptes reste accessible. Si `BRAWL_PLAYER_TAG` est renseigné, le collecteur de fond peut toujours le suivre.

## Collecte automatique

Le premier cycle démarre en arrière-plan avec le serveur. À chaque cycle, celui-ci relit dans SQLite
les tags principaux des comptes BSTracker et ajoute `BRAWL_PLAYER_TAG` s’il est renseigné.
Un tag partagé entre plusieurs comptes ou aussi présent dans `.env` est collecté une seule fois.
Avec un jeton `BRAWL_API_TOKEN` valide, le suivi des comptes fonctionne aussi sans tag historique.
La recherche et les favoris servent à consulter des profils. Seuls les profils principaux et le tag
historique rejoignent les cycles automatiques.

Fermer le navigateur ou se déconnecter laisse la préférence en base. Si tu changes de profil principal,
le serveur suit le nouveau tag au cycle suivant. L’archive de l’ancien tag reste disponible et sa collecte
continue tant qu’un autre compte ou le réglage historique le suit. La collecte met à jour les objectifs
des comptes pour les joueurs suivis et réserve la mise à jour des anciens objectifs locaux au tag historique.

Les joueurs sont collectés successivement. Par défaut, le serveur attend **15 minutes (900 secondes)**
après la fin de chaque cycle. La durée du cycle et les éventuelles pauses demandées par Supercell
peuvent donc allonger le délai entre deux collectes d’un même joueur. La dernière réussite complète connue reste visible en cas d’échec ultérieur pendant la vie du collecteur. Le seuil « Données anciennes » correspond à deux intervalles configurés.
Dans `.env`, `BRAWL_COLLECT_INTERVAL_SECONDS` règle cette attente en secondes. Utilise un nombre
strictement positif, puis redémarre le serveur pour appliquer la modification. Une valeur absente
ou invalide utilise l’intervalle par défaut. Les variables déjà définies dans l’environnement
PowerShell ont priorité sur `.env`.
Avec Docker Compose, une valeur explicite existante reste prioritaire sur le nouveau défaut.
Pour passer à 15 minutes, règle `BRAWL_COLLECT_INTERVAL_SECONDS=900` puis recrée le conteneur
`app` avec la configuration Compose de l’instance.

**Suivi automatique activé** confirme que le compte a choisi ce joueur. Le tableau de bord
indique séparément une collecte en cours, une erreur ou une indisponibilité. Il date la
**dernière collecte réussie** uniquement si le dernier résultat en mémoire pour ce tag contient
le profil et le journal, avec un relevé de trophées et une archive des parties sans erreur signalée. Cette collecte
peut venir d’une recherche, d’une actualisation ou du cycle automatique. La date n’est pas
conservée au redémarrage et n’est jamais déduite de l’heure de la dernière partie.

Le tableau de bord affiche les dernières données disponibles. **Actualiser** lance une collecte ou rejoint
celle déjà en cours pour le même joueur. Chaque collecte fait au plus un appel au profil et un
appel au journal. Le serveur relit le jeton et le tag historique à chaque cycle. Après une partie,
attends qu’elle soit visible dans l’API, puis actualise pour l’afficher.

Le terminal indique en UTC l’heure, l’origine, le résultat et le tag de chaque collecte, par exemple
`2026-12-08T12:15:30+00:00 collecte automatique | profil=OK | journal=OK (7 reçues) | joueur=#2ABC123`.
Si une route échoue, l’autre peut encore être enregistrée dans SQLite. Un joueur introuvable laisse
la collecte passer au suivant. Après une réponse 429, elle attend au moins le délai `Retry-After` indiqué
par Supercell avant de reprendre, ou l’intervalle habituel quand aucun délai positif n’est fourni.
Le serveur réessaie le joueur en erreur au cycle suivant tant qu’il est suivi.
Avec `--reload`, le processus qui sert le site arrête sa tâche avant que le
nouveau processus démarre sa propre collecte. **Ctrl+C** arrête le serveur et les collectes.

## Utilisation et erreurs

| Situation | Comportement |
| --- | --- |
| `.env` absent, valeur manquante ou valeur d’exemple | Message de configuration sur la page ; le serveur démarre quand même. |
| Jeton ou IP refusés (401/403) | Message invitant à vérifier le jeton et l’IP publique autorisée. |
| Joueur introuvable (404) | Message invitant à corriger le tag de joueur. |
| Limite de requêtes (429) | Invitation à attendre avant de réessayer. |
| Maintenance, erreur serveur, connexion impossible ou délai dépassé | Message d’indisponibilité. Si le journal est inaccessible, la page affiche les dernières parties archivées et leur total. |
| Une seule des deux routes échoue | L’autre section reste affichée si sa requête a réussi. |
| Journal vide | Message « Aucune partie récente ». Le profil et le total archivé restent visibles. |
| Base locale inaccessible | Message « Archive locale indisponible ». Les parties reçues de l’API restent affichées. |
| Champ absent dans une partie | Mention « non renseigné » ou « Non fournie », sans bloquer les autres parties. |

Les parties sont triées par date décroissante avant d’en retenir cinq. Si une date est absente
ou illisible, la partie est placée après les dates connues. Le brawler est recherché par **tag**
dans toutes les équipes ou tous les joueurs, et non par sa position dans la liste ; les listes
de brawlers du mode Duels sont aussi prises en charge. Les noms des cartes viennent de l’API.
Un mode inconnu reste affichable.

## Archive locale des parties

À chaque collecte automatique ou manuelle, une réponse valide du journal est enregistrée
dans `battles.sqlite3` à la racine du dépôt. Le serveur réutilise la même réponse pour afficher
les cinq dernières parties. SQLite est fourni avec Python via le module `sqlite3`.

Chaque ligne conserve le tag normalisé du joueur et l’objet JSON complet reçu pour la partie,
y compris ses champs optionnels comme `battle.type`, `trophyChange` ou les participants.
Une clé unique combine le tag et l’instant de `battleTime` converti en UTC. Si la date est
inexploitable, la clé utilise une empreinte SHA-256 du JSON aux clés triées. Deux réponses
identiques pour le même joueur sont donc reconnues, et SQLite conserve la première version
d’une partie même si deux actualisations écrivent au même moment.

Le compteur **N parties archivées** est lu dans SQLite pour le tag configuré. Le fichier
conserve les parties après un redémarrage. Si le journal ne répond plus, la page affiche
jusqu’à cinq parties issues de l’archive avec une indication de leur provenance.

## Récapitulatifs hebdomadaires

Ouvre **Récaps** depuis ton profil, le Classé ou un club, ou saisis le tag sur `/recaps`. Choisis la semaine puis télécharge la carte PNG, copie le lien public ou partage-le. La semaine en cours est provisoire. Les archives peuvent être incomplètes. Le [guide des récapitulatifs](docs/recaps.md) détaille les calculs, les essais locaux et la checklist de livraison groupée.

## Clubs et e-sport

Depuis **Clubs** (`/clubs`), recherche un tag pour ouvrir la fiche et comparer les membres. Les favoris et le suivi automatique se gèrent séparément. Consulte [les règles de calcul, les quotas et la procédure de reprise](docs/clubs.md).

## Classé V2

Sur `/ranked` ou `/joueurs/TAG/ranked`, le bilan exploite toutes les entrées archivées de type `soloRanked` et `teamRanked`. Le journal donne accès à toutes les entrées filtrées, 20 par page. Les accès rapides se trouvent au-dessus du rang. Le tri d’un tableau ne change pas la chronologie du journal. Trie les tableaux en cliquant sur les en-têtes. Choisis un mode pour consulter ses cartes, puis une carte pour comparer les brawlers. Sur une carte, la comparaison conserve les autres brawlers et met le choix actif en évidence. Le taux de victoire divise les victoires par les victoires plus les défaites. Un tiret indique qu’aucune partie n’est décisive.

Le tableau des coéquipiers exige **5 parties communes ou plus** après filtrage. Clique sur un pseudo pour ouvrir son profil par tag. Le filtre **Coéquipier** permet de choisir un partenaire dès la première partie dans le périmètre des autres filtres. Les homonymes sont distingués par leur tag.

Le [suivi des champs de l’API par BrawlTools](https://api.brawltools.net/sc_api_changes) signale sur le [profil Supercell](https://developer.brawlstars.com/#/documentation) les champs facultatifs `rankedRankName`, `rankedRank`, `rankedElo` et `rankedSeasonId`. La page affiche le dernier relevé daté du profil. Le nom est repris tel quel, avec le numéro de rang en repli. Seul un entier positif ou nul reçu dans `rankedElo` fournit l’ELO. Les records, le rang d’un brawler, le placement et les variations de trophées ne servent jamais à le calculer.

Le premier profil exploitable crée la table facultative `ranked_profile_points` dans la base principale. Les sauvegardes SQLite incluent donc les relevés de rang et d’ELO, y compris les lots chiffrés et externalisés. Les anciennes archives restent restaurables. Pour la mise à jour des outils de reprise et l’import éventuel d’un fichier de test séparé, voir [Classé V2 et sauvegardes](docs/sauvegardes-ovh.md#classe-v2).

La table conserve chaque changement et un premier relevé par jour UTC, avec l’heure de dernière observation. La courbe apparaît dès deux valeurs datées sur la période. Elle peut inclure les changements de saison. Les relevés décrivent le compte entier, sans attribution à une partie ou à un coéquipier. Les variations entre deux collectes et l’historique antérieur ne peuvent pas être reconstitués. Aucun appel réseau supplémentaire.

## Parties à trophées par mode et par carte

Depuis ton tableau de bord, ouvre **Modes** (`/modes`). La liste présente les modes joués, du plus au moins fréquent, avec le nombre de parties et de cartes distinctes. Les formats Solo, Duo et Trio partagent l’entrée **Survivant**. [Noms des modes dans l’assistance Supercell](https://support.supercell.com/brawl-stars/fr/articles/game-modes-13.html)

Choisis un mode, puis une carte pour ouvrir son bilan, son plan et la comparaison des brawlers joués. Le brawler filtré est mis en évidence aux côtés des autres sélections. La période, le brawler et, dans Survivant, le format restent dans l’URL. Le lien du mode dans le fil d’Ariane restaure ces filtres. Par exemple, ouvre **Modes › Survivant**, sélectionne **Duo**, puis ouvre **Skull Creek**. Le retour par **Survivant** conserve le filtre **Duo**.

Le lien **Bilan global par carte** ouvre `/cartes`. Les anciens liens et leurs paramètres `period`, `mode`, `brawler`, `format` et `map` restent utilisables. L’ensemble du parcours lit SQLite même lorsque Supercell est inaccessible.

Les bilans des modes incluent les parties reconnues sans carte renseignée. Les listes et bilans des cartes utilisent les entrées dont le nom de carte est renseigné. Une même carte Survivant regroupe ses formats. Les cartes homonymes de modes différents ont des bilans distincts dans **Modes**. La règle de reconnaissance est dans `app/battle_types.py`.
Le journal peut utiliser `battle.type = "ranked"` pour une partie à trophées. Les types `soloRanked` et `teamRanked` restent réservés au Classé dans le tracker.

| Exemple de champs du journal | Traitement |
| --- | --- |
| `ranked`, `battle.trophyChange = -4`, carte de Braquage | Une entrée à trophées avec un gain net de −4. |
| `ranked`, carte nommée avec `event.id = 15000132`, Brawlball, `battle.trophyChange = 0` | Une entrée avec une variation connue et nulle. |
| Même type, carte et mode avec `battle.trophyChange` absent | Une entrée avec une variation inconnue. La carte identifiée et le mode compatible corroborent le type. |
| `ranked` sans variation exploitable ni carte identifiée dans la série d’IDs `15xxxxxx` et mode compatible | Entrée ambiguë écartée. |
| `friendly`, `soloRanked`, `teamRanked`, défi ou type manquant | Entrée écartée du bilan à trophées. |

Une variation entière non nulle est un indice fort pour le type `ranked`. Un zéro ou une variation manquante ou illisible demande les autres indices de la table. Un ID d’événement nul ou négatif et les modes explicitement hors trophées, comme la Partie libre ou le Créateur de cartes, écartent l’entrée même si une variation figure dans le journal. Ce sont des règles d’interprétation du journal archivé.
[Exemple de journal avec `ranked` et variation non nulle](https://github.com/pascalaigner/brawl-stars-club-league) · [Notes de Supercell sur la Partie libre](https://supercell.com/brawlstars/en/blog/release-notes/release-notes-february-2026/)

Le taux de victoire divise les victoires par les victoires plus les défaites. Solo, Duo et Trio partagent la même ligne par nom de carte et affichent leur volume et leurs trophées. En Duels, `battle.trophyChange` compte une fois pour la carte. Chaque sélection participe à la comparaison des résultats du match.

La page Modes classe les modes du joueur par nombre de parties archivées. Chaque carte affiche le symbole du mode, le volume joué et les résultats connus. En Survivant, le compteur Top 1 indique les premières places observées en Solo, Duo et Trio. [Source des icônes de mode](https://github.com/Brawlify/CDN/tree/b97ef0c5e578bf10750f2f39255703143b869af0/game-modes/regular)

Les distributions Survivant utilisent `battle.rank` pour le joueur en Solo et pour son équipe en Duo ou Trio. Les places valides vont de 1 à 10 en Solo, de 1 à 5 en Duo et de 1 à 4 en Trio standard. Une place manquante ou invalide compte dans le volume, et seuls les classements exploitables entrent dans les fractions et les pourcentages. En solo, les places 1 à 4 donnent une victoire et la 5e une égalité. En duo et trio, les places 1 et 2 donnent une victoire et la 3e une égalité. Les places valides suivantes donnent une défaite. Voir la [règle commune et son utilisation future dans Discord](docs/product-analytics-v3/survivant.md).
[Modes Survivant de Supercell](https://support.supercell.com/brawl-stars/fr/articles/game-modes-13.html) · [Exemple d’une partie Trio à quatre équipes](https://brawlify.com/player/R0G2YLUL8/battles)

« Mes classements en Survivant » utilise les filtres et la carte ouverte. Sur le bilan global sans carte ouverte, le bilan des places couvre toutes les cartes qui correspondent aux filtres. Un format non renseigné est signalé séparément.

Les miniatures et les grands plans utilisent les mêmes aperçus locaux via `/cartes/apercu/{image_id}.webp`. Le catalogue couvre **1 399 IDs** du CDN Brawlify vérifiés le 6 décembre 2026. `event.id` correspond à un aperçu WebP dans `app/data/map_previews.zip`. Un ancien match sans ID peut utiliser le nom de la carte s’il correspond à une seule image. Un aperçu indisponible laisse la carte accessible.
[Catalogue des aperçus](app/data/map_previews.json) · [Source des images Brawlify](https://github.com/Brawlify/CDN/tree/b97ef0c5e578bf10750f2f39255703143b869af0/maps/regular) · [Règlement Supercell sur les contenus de fans](https://supercell.com/en/fan-content-policy/fr/)

## Historique des trophées

Le premier profil valide crée un relevé du compte et de chaque brawler présent. Les dates
sont enregistrées en UTC dans `battles.sqlite3`. Les tables de suivi s’ajoutent au fichier
existant et les parties déjà archivées sont conservées. Le site réutilise le profil reçu
pendant la collecte. Une panne du journal laisse le suivi du profil
fonctionner et une panne du profil laisse l’archivage des parties fonctionner.

Le relevé du compte est identifié par le tag normalisé. Pour chaque brawler, le site garde
son ID Supercell et son nom. Un nouveau relevé est ajouté lorsque les trophées du compte
changent, ou, pour un brawler, lorsque ses trophées ou son `prestigeLevel` changent.
La comparaison se fait avec le dernier relevé dans la même transaction SQLite. Deux
actualisations identiques ne créent qu’un seul point et un retour à une ancienne valeur
est enregistré comme une nouvelle évolution.

Un prestige absent reste inconnu pour le relevé concerné. Si seuls les trophées changent,
le point peut contenir un prestige inconnu et les comparaisons suivantes utilisent la
dernière valeur de prestige confirmée. Un prestige de zéro explicitement fourni est enregistré.

Sur le profil, le **Niveau de prestige** additionne les niveaux de prestige des brawlers. Si un niveau manque, le total est indisponible.

Dans **Évolution du compte**, chaque courbe représente le dernier relevé par jour calendaire en heure de Paris. **Voir les relevés** conserve le détail horodaté des observations.

La série **Trophées de prestige** additionne les compteurs des brawlers au prestige confirmé. Le tracker ramène les compteurs au cumul de prestige avant de les additionner. Par exemple, au prestige 2, 300 sur le palier donnent 1 300, comme un total de carrière de 2 300. Un cumul de prestige déjà à 1 300 garde sa valeur. Un champ de prestige absent laisse les autres contributions visibles. Si aucun niveau n’est connu et que le profil contient des brawlers, le total reste indisponible. [Règles de prestige de Supercell](https://support.supercell.com/brawl-stars/en/articles/prestige.html)

Les nouveaux relevés de prestige utilisent une série dédiée. Les anciens totaux sont conservés dans SQLite et la courbe corrigée commence au premier relevé exploitable. Les anciens agrégats et les changements par brawler ne permettent pas de retrouver la liste complète et les compteurs fournis à chaque collecte. La variation sur sept jours compare les relevés de la série corrigée.

Sous les trophées du compte, **Suivi commencé aujourd’hui** s’affiche le jour du premier
relevé tant que le total n’a pas changé. Ensuite, l’indicateur affiche l’écart entre le
total actuel et le premier relevé du compte.

## API et confidentialité

Le serveur appelle uniquement ces routes de l’[API officielle](https://developer.brawlstars.com/#/documentation) :

```text
GET https://api.brawlstars.com/v1/players/{tag}
GET https://api.brawlstars.com/v1/players/{tag}/battlelog
```

Le `#` du tag est encodé en `%23`. Le jeton est envoyé dans l’en-tête `Authorization: Bearer …`
**uniquement par le serveur**. Il n’est inclus ni dans le HTML, ni dans une URL, ni dans les logs
de l’application. Les corps d’erreur bruts de l’API ne sont pas affichés ni journalisés.
Les ressources HTML/CSS sont locales, sans dépendance à un CDN.

`.env`, `.venv/`, `battles.sqlite3` et les fichiers auxiliaires SQLite sont exclus par `.gitignore`.
Garde ton jeton et ta base sur ton PC. L’archive se remplit à partir du journal de parties récent
fourni par l’API à chaque collecte.

## Portraits et noms des brawlers

Les 111 IDs du [catalogue](app/data/brawler_catalog.json) ont un portrait, vérifié le 6 décembre 2026.
Les liens d’origine sont conservés par ID dans le catalogue. Le kit fournit des images redimensionnées à 240 px de large, enregistrées en WebP sans perte dans `app/static/brawler-portraits/`.
[Fan Kit Supercell](https://fankit.supercell.com/d/YvtsWV4pUQVm/game-assets?asset-type18=Brawler+Portraits)

Les noms français proviennent du catalogue français Brawlify et des notes officielles de Supercell. Les IDs sont recoupés avec BrawlAPI.
[Catalogue français Brawlify](https://brawlify.com/fr/brawlers) · [Notes de patch Supercell](https://supercell.com/brawlstars/fr/blog/release-notes/notes-de-patch-aout-2026/)

Les portraits sont servis depuis le site local. La recherche accepte les noms français et ceux de l’API. Si un portrait manque, le nom reste visible à côté d’un emplacement neutre.

Les portraits appartiennent à leurs ayants droit. BSTracker est un projet de fans indépendant de Supercell.

## Équipements de la collection

Dans **Ma collection** sur le tableau de bord, les gadgets, les pouvoirs star et les hypercharges affichent la quantité possédée et le total disponible. Le site calcule le premier à partir du profil déjà chargé et lit le second dans le catalogue local. Un **?** indique que le total disponible de cette catégorie est inconnu. La mention **Données partielles** décrit la quantité possédée quand le profil est incomplet.

L’[instantané local des équipements](app/data/equipment_catalog.json) a été vérifié le **7 décembre 2026**. Chaque maximum compte les IDs distincts de sa catégorie pour les **109 brawlers disponibles** à cette date, y compris les brawlers verrouillés pour le joueur.

| Équipement | Maximum | Couverture des brawlers disponibles | Source |
| --- | ---: | ---: | --- |
| Gadgets | **218** | 109 sur 109 | [BSInfo – Gadgets](https://api.bsinfox.com/gadgets?lang=en) |
| Pouvoirs star | **218** | 109 sur 109 | [BSInfo – Pouvoirs star](https://api.bsinfox.com/starpower?lang=en) |
| Hypercharges | **109** | 109 sur 109 | [BSInfo – Hypercharges](https://api.bsinfox.com/hypercharge?lang=en) |

Les trois listes contiennent les mêmes IDs de brawler que le répertoire BSInfo. Les gadgets et pouvoirs star des 108 brawlers disponibles dans le relevé BrawlAPI antérieur ont les mêmes IDs dans les deux sources. Les équipements des Grenouilles du tonnerre figurent dans les notes de Supercell. Chaque ID retenu dans les trois catégories a une possession observée par BSInfo. Les hypercharges sont comptées dans leur propre liste. [Liste des brawlers BSInfo](https://api.bsinfox.com/brawlers?lang=en) · [Liste des brawlers BrawlAPI](https://api.brawlapi.com/v1/brawlers.json) · [Notes de novembre 2026](https://supercell.com/brawlstars/fr/blog/game-updates/notes-de-patch-novembre-2026/)

Le relevé écarte Buzz l’Éclair, temporaire lors de l’événement Toy Story de 2024–2025. Les équipements de Rey et Ruby étaient annoncés pour Brawlidays et leur possession restait à zéro dans les listes au moment de la vérification. [Événement Toy Story](https://supercell.com/brawlstars/en/blog/release-notes/patch-notes-toy-story/) · [Annonce Brawlidays](https://www.youtube.com/watch?v=MZjnXoCOoPk)

## Catalogue des skins

Depuis **Ma collection** sur le tableau de bord, ouvre **Catalogue des skins** (`/skins`). Le lien **Voir les skins** d’une fiche de ton tableau de bord ouvre la même page avec le brawler sélectionné. La recherche par nom et les filtres de brawler et de rareté se combinent dans l’URL. Les résultats s’affichent par pages de 24. Le catalogue et ses illustrations fonctionnent hors ligne dès le premier lancement, sans fichier `.env` ni base `battles.sqlite3`.

L’instantané local vérifié le **7 décembre 2026** contient **1 172 skins pour 108 des 111 brawlers** du projet. Les noms de skins et leurs IDs viennent de `GET /skins?lang=fr` de BSInfo, dont la réponse est datée du 28 novembre 2026. Le rattachement se fait par ID Supercell. Les noms français des brawlers sont lus dans `app/data/brawler_catalog.json`. [Documentation BSInfo API](https://api.bsinfox.com/dev) · [Données de l’instantané](app/data/skin_catalog.json)

Les apparences par défaut sont écartées à partir de `characters.DefaultSkin` ou, pour Rey et Ruby, de leur unique entrée au nom du brawler. Buzz l’Éclair (`16000088`) est absent de la réponse BSInfo. Rey (`16000112`) et Ruby (`16000113`) ont uniquement une apparence de base dans cette réponse. [Référence des données de jeu BrawlAPI](https://brawlapi.com/#game-csv)

Les catégories de rareté viennent de BSInfo. Le libellé **Collector** reprend sa catégorie du même nom. Les **42** skins sans catégorie renseignée affichent **Rareté inconnue**. [Raretés BSInfo](https://api.bsinfox.com/skin_rarity?lang=fr)

Les **1 172 illustrations** sont liées aux IDs de skins du dépôt BSInfo CDN. Les vignettes WebP de 320 px maximum et la notice MIT du dépôt sont conservées dans `app/data/skin_images.zip`. Les illustrations appartiennent à leurs ayants droit. [Source des images BSInfo CDN](https://github.com/lot-xq/BSInfo-CDN/tree/4fa92834958b90b8b5a52c3576708fccbf93bc60/brawlers/skins) · [Règlement Supercell sur les contenus de fans](https://supercell.com/en/fan-content-policy/fr/)

### Données personnelles de skins

Dans `/skins`, clique sur **Je possède ce skin** pour le retrouver avec le filtre **Ma collection**. La carte porte alors la mention **Déclaré manuellement**. Le bouton **Retirer ma déclaration** annule cette sélection. Pour essayer depuis Colt, ouvre `/brawlers/16000001`, clique sur **Voir les skins** et recherche « rockeur ». Le filtre **Rare** peut être combiné avec la recherche et le filtre personnel.

Le suivi manuel fonctionne hors ligne après avoir choisi un profil principal. Les déclarations sont conservées dans `battles.sqlite3` par compte, tag et ID de skin. Si un skin déclaré a aussi été vu équipé, retirer la déclaration garde l’observation partagée par tag.

La copie archivée du Swagger de l’API officielle décrit `brawlers[*].skin` dans le profil `GET /v1/players/{tag}`. L’objet contient `id` (entier) et `name`. Il renseigne le skin équipé du brawler. La collecte enregistre le statut **Vu sur mon compte** quand le tag du profil correspond et que l’ID du skin appartient à ce brawler dans le catalogue local. Le modèle public du journal `GET /v1/players/{tag}/battlelog` laisse `BattleResult` sans champ de skin documenté. Le suivi se fonde sur les skins équipés et les déclarations manuelles pour compléter l’inventaire. [Portail Supercell](https://developer.brawlstars.com/#/documentation) · [Schéma Swagger archivé](https://gist.github.com/Darkiee12/96b25934b775a2393328891384a57bb1) · [Lecture du champ équipé par BrawlPeek](https://www.brawl-peek.com/en/help/about_the_technology)
[Règlement de Supercell sur les contenus créés par les fans](https://supercell.com/en/fan-content-policy/fr/)

## Tests sans clé réelle

Depuis la racine du dépôt :

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Les tests utilisent `httpx.MockTransport`, des réponses fictives dans `tests/fixtures/` et une base SQLite
temporaire. Ils vérifient le rendu HTML de l’accueil et du tableau de bord avec leur propre configuration.
Ils couvrent notamment le tri et la limite de cinq parties, les équipes et joueurs en Showdown,
le rafraîchissement, les changements d’heure, les variations positives/négatives/nulles, les champs
manquants, les erreurs API/réseau, l’échappement HTML et l’absence du jeton dans le HTML et les logs.
La fixture de sept parties vérifie que cinq restent affichées et que le compteur passe de 7 à 7 lors
d’un nouvel appel avec la même réponse, puis à 8 après l’ajout d’une partie. Un test lance aussi deux
écritures simultanées dans la même base.
Le suivi des trophées est testé avec deux brawlers, des actualisations identiques et simultanées,
des hausses et baisses, des changements de prestige et une archive de parties créée par la V1.
Les tests de collecte couvrent le démarrage sans visite, un clic pendant la collecte, la reprise
après une erreur et l’arrêt du serveur avec une requête ou une écriture en cours.

Le démarrage local peut aussi être vérifié, serveur lancé, depuis un deuxième terminal PowerShell :

```powershell
(Invoke-WebRequest -Uri http://127.0.0.1:8000 -UseBasicParsing).StatusCode
```

Le résultat attendu est `200`, même sans configuration. L’accueil affiche le formulaire de recherche.

### À valider avec ton compte

La récupération d’un vrai profil Brawl Stars nécessite ton jeton et une IP autorisée. Après configuration et choix du profil principal, ouvre **Tableau de bord**.

1. Vérifie que le pseudo, le tag et le total de trophées correspondent au jeu.
2. Compare les cinq dernières parties, leurs brawlers, cartes et résultats avec ton journal en jeu.
3. Relève **N parties archivées**, puis clique sur **Actualiser** avec un journal inchangé. Le total reste stable.
4. Joue une partie, attends qu’elle apparaisse dans le journal et clique sur **Actualiser**. Vérifie son apparition et l’augmentation du total.
5. Redémarre le serveur et vérifie que le total est toujours là. Coupe temporairement la connexion Internet puis actualise pour vérifier que la page garde le total et les parties archivées.
6. Au premier relevé de trophées, vérifie que **Suivi commencé aujourd’hui** apparaît et note le total de départ. Après une partie qui fait varier le total, clique sur **Actualiser** et compare l’écart affiché avec ce total de départ. Redémarre le serveur pour vérifier que le même point de départ est utilisé.

## Structure

```text
app/
  main.py             # Page FastAPI et cycle de vie du serveur
  collection.py       # Collecte partagée et planification
  config.py           # Lecture de .env et normalisation du tag
  brawl_api.py        # Client HTTP officiel et messages d’erreur
  battle_archive.py   # Stockage SQLite et lecture des parties archivées
  battle_time.py      # Lecture des dates du journal
  trophy_history.py   # Relevés SQLite du compte et des brawlers
  presentation.py     # Tri, recherche du brawler et formatage
  templates/home.html
  templates/dashboard.html
  static/             # CSS et icône locales
tests/                # Tests isolés et réponses API simulées
```


## Audience et administration

Avant lancement, consulter le [dossier de revue BSTracker](docs/rebranding/finalisation/README.md) pour les prérequis juridiques, la simulation de conservation et la mise à niveau des validateurs SQLite.

Umami Cloud est coupé par défaut (`BRAWL_UMAMI_ENABLED=0`), même avec les anciens identifiants. Voir la [procédure](docs/rebranding/finalisation/umami.md) avant toute réactivation.
Il est réservé à la navigation publique anonyme. Les pages sont regroupées par type sans transmettre les tags, les pseudos ou les paramètres de recherche.
L’espace `/admin` présente la croissance des comptes, les profils suivis, les cycles du collecteur,
les appels Supercell et les archives SQLite. La section **Utilisateurs** est paginée et permet
de rechercher un compte sans mettre son adresse email dans l’URL. Les métriques en mémoire
repartent à zéro à chaque redémarrage du processus.
Ses droits sont accordés à un compte existant uniquement depuis le serveur.

Voir [le guide de déploiement, d’activation et de vérification](docs/statistiques-admin.md).
