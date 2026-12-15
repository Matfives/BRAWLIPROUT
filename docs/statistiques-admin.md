# Statistiques Umami et administration

Cette version ajoute `/admin` en lecture seule et une mesure d’audience Umami Cloud facultative.
Elle ne change pas le domaine public et n’installe pas Umami sur le VPS.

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

Ajouter les deux variables suivantes, ou remplacer leurs valeurs si elles existent déjà :

```dotenv
BRAWL_UMAMI_WEBSITE_ID=4341fb32-ff83-4afa-9955-2901b45ffe2e
BRAWL_UMAMI_DOMAINS=brawliprout.fr
```

L’identifiant du site Umami est public : ce n’est ni une clé API ni un mot de passe.
Enregistrer dans nano avec Ctrl+O, Entrée puis Ctrl+X.

```bash
compose_prod config --quiet && compose_prod up -d --build
compose_prod exec -T app python -m app.admin_access grant Matfives
compose_prod ps
```

L’attribution exige que `Matfives` existe déjà et stocke son identifiant de compte en base.
Aucun compte ne devient administrateur automatiquement à l’inscription. Aucun mot de passe n’est modifié.
Se connecter avec le compte Matfives habituel puis ouvrir `/admin`, ou le menu du compte → Administration.
Le tableau de bord affiche des totaux et les comptes paginés (50 par page).
Les états de collecte proviennent du dernier résultat en mémoire par profil principal, automatique ou manuel,
et repartent à « Pas encore observée » après redémarrage. Les parties sont comptées par archive de joueur,
pas comme matchs uniques entre joueurs. Aucun historique de visites antérieur n’est reconstitué.

Retirer les droits, avec effet dès la requête suivante :

```bash
compose_prod exec -T app python -m app.admin_access revoke Matfives
```

Ne pas utiliser `docker compose down -v` : cela supprimerait les volumes persistants.
Pour une mise à jour ou un retour arrière du compte Brawliprout, suivre les contrôles SQLite et les consignes du [guide OVHcloud](deploiement-ovh.md#mettre-à-jour-un-site-déjà-en-ligne).

## Vérifier Umami

1. Ouvrir le site public déconnecté dans un navigateur sans bloqueur, DNT ou GPC pour ce test.
2. Consulter l’accueil puis une fiche joueur.
3. Se connecter à https://cloud.umami.is/ et sélectionner Brawliprout.
4. Vérifier les événements sur `/` et `/joueurs/detail`. Les valeurs des tags ne sont pas envoyées.
5. Vérifier qu’un compte ordinaire reçoit un refus sur `/admin`, et qu’un visiteur est redirigé vers la connexion.

Le suivi est désactivé si l’identifiant est vide/invalide ou le domaine absent de la liste.
Les parcours d’authentification, les paramètres, l’administration et l’espace local excluent le suivi. Une session ouverte désactive aussi le suivi, y compris sur l’accueil et les profils publics.
Les pages publiques anonymes envoient le patron du chemin (paramètres remplacés par `detail`),
un titre fixe, l’origine du référent, la langue et la taille d’écran. Aucune query string,
aucun pseudo, identifiant de compte ou tag de joueur n’est transmis dans l’événement.
Les préférences DNT/GPC et `localStorage['umami.disabled'] = '1'` sont respectées.
Un bloqueur peut empêcher la mesure sans empêcher le fonctionnement du site.
Ce filtrage ne constitue pas une garantie de conformité réglementaire ni une mesure exhaustive des visiteurs.

Le bouton Umami ouvre le tableau de bord privé du service, avec sa propre connexion.
Aucun lien de partage public n’est activé et aucune clé API Cloud payante n’est nécessaire.

## Domaine canonique

Renseigner le domaine canonique du site dans Umami et dans `BRAWL_UMAMI_DOMAINS`. Si plusieurs domaines servent l’application pendant une transition, les séparer par des virgules. Conserver le même `BRAWL_UMAMI_WEBSITE_ID` pour garder l’historique d’audience. Redéployer pour appliquer les variables d’environnement Compose.

## Vérifications de développement

```bash
python -m pytest -q
node --test tests/test_analytics_script.cjs
```

Documentation : https://docs.umami.is/docs/tracker-functions
