# Statistiques Umami et administration

La section [Esport](esport-v1.md) de `/admin` permet la consultation en lecture seule avec journalisation des accès. La mesure d’audience Umami Cloud reste facultative.

## Déployer sur le VPS existant

Après fusion de la PR dans `main`, se connecter en SSH puis :

```bash
cd /home/ubuntu/BRAWLIPROUT
compose_prod() {
  sudo docker compose -p brawliprout-prod -f compose.yaml -f compose.prod.yaml "$@"
}
```

Faire une sauvegarde cohérente avant le déploiement (ne pas copier le fichier SQLite ouvert directement) :

```bash
(
  set -e
  umask 077
  mkdir -p ./backups
  backup_name="avant-admin-$(date -u +%Y%m%dT%H%M%SZ).sqlite3"
  compose_prod exec -T app python -m app.sqlite_backup /data/battles.sqlite3 "/data/$backup_name"
  compose_prod cp "app:/data/$backup_name" "./backups/$backup_name"
  compose_prod exec -T app rm -- "/data/$backup_name"
)
```

Si la sauvegarde échoue, résoudre l’erreur avant de poursuivre.

```bash
git pull --ff-only origin main
nano .env
```

Garder la mesure désactivée. Le [guide de finalisation](rebranding/finalisation/umami.md) prévaut sur les anciennes instructions.

```dotenv
BRAWL_UMAMI_ENABLED=0
BRAWL_UMAMI_WEBSITE_ID=
BRAWL_UMAMI_DOMAINS=
```

Enregistrer dans nano avec Ctrl+O, Entrée puis Ctrl+X.

```bash
compose_prod config --quiet && compose_prod up -d --build
compose_prod exec -T app python -m app.admin_access grant Matfives
compose_prod ps
```

L’attribution exige que `Matfives` existe déjà et stocke son identifiant de compte en base.
Aucun compte ne devient administrateur automatiquement à l’inscription. Aucun mot de passe n’est modifié.
Se connecter avec le compte Matfives habituel puis ouvrir `/admin`, ou le menu du compte → Administration.
La liste des utilisateurs affiche 50 comptes par page et réserve les emails à cette section.
Les recherches et filtres passent par un formulaire POST avec jeton CSRF. Les routes sont privées
et les réponses administratives sont servies avec `Cache-Control: no-store`.

### Comprendre les métriques

- **Inscriptions.** La création des nouveaux comptes renseigne `brawliprout_accounts.created_at`.
  Les séries comptent les comptes encore présents dont la date est connue. Le cumul exclut les
  anciens comptes sans date ainsi que les comptes supprimés.
- **Activité.** Un compte est compté si une session encore valide contient une activité dans
  la période. Les sessions expirées ou révoquées ne permettent plus de mesurer cette activité.
  Les dates de dernière connexion et de dernière activité utilisent uniquement ces sessions.
- **Tracking.** Les tags principaux des comptes et le tag historique éventuel sont dédupliqués.
  Les favoris et recherches restent indépendants de l’inscription aux cycles. L’ancienneté est
  estimée à partir du dernier résultat complet conservé en mémoire et d’un seuil égal à deux fois
  l’attente configurée.
- **Collecteur.** Les dates, durées et résultats des cycles sont propres au processus. L’heure
  estimée du prochain cycle tient compte de l’attente réellement appliquée après la fin du cycle.
  Une alerte de couverture signale au moins 25 entrées toutes inédites après un résultat précédent
  qui avait déjà archivé des parties. Le nombre de parties éventuellement manquées est inconnu.
- **API Supercell.** Les compteurs conservent jusqu’à 720 heures UTC en mémoire. Les fenêtres
  incluent l’heure en cours. Les appels mutualisés sont attribués à l’origine du premier appel.
  La latence moyenne mesure la demande HTTP avec son transport. Aucun tag, chemin, en-tête ou corps
  de réponse n’est utilisé comme dimension de métrique.
- **Parties.** Les séries utilisent `battles.archived_at` pour les nouvelles entrées et la date
  de jeu pour la répartition des modes. Un même match peut apparaître dans les archives de plusieurs
  joueurs. Les colonnes de date sont ajoutées au premier enregistrement concerné et restent vides
  sur les lignes anciennes. Les jours sont calculés dans le fuseau Europe/Paris.
- **Infrastructure.** L’espace libre correspond au volume de la base configurée et le pic de
  mémoire résidente au processus applicatif sur Linux. Ces chiffres ne décrivent pas tout le VPS.

### Remontée future des sauvegardes

L’application affiche l’indisponibilité des preuves de sauvegarde et de transfert. Une future
intégration pourra lire un fichier d’état minimal, produit côté hôte après les opérations
vérifiées et publié par renommage atomique. Limiter le contenu aux dates, tailles et résultats
agrégés. Donner au conteneur un accès en lecture seule au fichier dédié, sans lui donner accès
aux archives, clés de chiffrement, identifiants S3 ou au socket Docker.

Retirer les droits, avec effet dès la requête suivante :

```bash
compose_prod exec -T app python -m app.admin_access revoke Matfives
```

Ne pas utiliser `docker compose down -v` : cela supprimerait les volumes persistants.
Pour une mise à jour ou un retour arrière du compte Brawliprout, suivre les contrôles SQLite et les consignes du [guide OVHcloud](deploiement-ovh.md#mettre-à-jour-un-site-déjà-en-ligne).

## Vérifier la désactivation

La section privée affiche la désactivation. Contrôler l’absence de requête de mesure en suivant la [procédure dédiée](rebranding/finalisation/umami.md). Les compteurs de fonctionnement restent disponibles.

## Vérifications de développement

```bash
python -m pytest -q
node --test tests/test_analytics_script.cjs
```

Documentation : https://docs.umami.is/docs/tracker-functions
