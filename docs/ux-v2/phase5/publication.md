# Publication et exploitation · procédure à exécuter après accord

Cette phase reste locale. Aucun contrôle distant ni changement du VPS n’a été réalisé. Les commandes ci-dessous supposent la configuration décrite dans le [guide OVH](../../deploiement-ovh.md). Arrêter la procédure en cas de divergence, de sauvegarde invalide ou de doute sur le volume actif.

## Checklist Git et GitHub

- [ ] Vérifier `git status -sb`, `git rev-parse HEAD`, `git log --oneline aa68e8b..HEAD` et les fichiers de la branche. Comparer le SHA à celui du compte rendu final. Vérifier les captures et l’absence de secrets. Exécuter `git fetch origin` après autorisation et revoir `git diff --stat origin/dev...HEAD`.
- [ ] Publier par `git push -u origin feature/ux-visual-v2` sans forcer. Ouvrir une PR en brouillon vers `dev` avec le rapport, les mesures et les limites. Repasser la suite Python sur tout nouveau candidat.
- [ ] Attendre les contrôles du [workflow Docker](../../../.github/workflows/docker-beta.yml) sur le dernier SHA. Vérifier persistance/restauration, proxy et cookies HTTPS, sauvegarde Linux avec quarantaine, systemd, age, tests S3 et exercice de reprise selon les conditions des jobs. Un job sauté ne vaut pas validation. La suite Python complète est distincte.
- [ ] Après revue et accord, sortir du brouillon puis fusionner vers `dev`. Ouvrir la PR `dev` vers `main`, revoir aussi les autres changements éventuels. Répéter les contrôles et les essais sur préproduction. Faire approuver la fusion et relever le SHA de `main` à déployer. Obtenir l’autorisation d’intervention OVH séparément.

## Préparation et sauvegarde

Dans une session SSH dédiée, vérifier que le dépôt est propre, sur `main`, et correspond à la version stable en service. Conserver son SHA, son image et la configuration active. Si une restauration a déjà eu lieu, **ajouter** `-f compose.restore.yaml` à la fonction avant tout usage et conserver `BRAWL_RESTORE_VOLUME`. Reprendre toute autre surcharge effectivement utilisée.

```bash
cd /home/ubuntu/BRAWLIPROUT
compose_prod() {
    sudo docker compose -p brawliprout-prod -f compose.yaml -f compose.prod.yaml "$@"
}
volume_app() {
    sudo docker inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$(compose_prod ps -q app)"
}
git status -sb
stable=$(git rev-parse HEAD)
volume=$(volume_app)
printf 'Stable %s · volume %s\n' "$stable" "$volume"
compose_prod config --quiet
compose_prod ps
```

- [ ] Contrôler le nom du volume, normalement `brawliprout-prod_data`, et conserver un repère de persistance (dernier relevé daté et effectif connu). Si le nom est vide ou inattendu, suspendre.
- [ ] Déclencher le lot vérifié puis contrôler le journal, son empreinte et son externalisation selon les guides [sauvegarde](../../sauvegardes-ovh.md) et [hors site](../../sauvegardes-externalisees.md). Ne continuer qu’après succès. Ne jamais copier le fichier SQLite à chaud. La phase 5 ne requiert aucune migration ni mise à jour des validateurs.

```bash
sudo systemctl start brawliprout-backup@pre-deploy.service &&
sudo systemctl start brawliprout-offsite.service
sudo journalctl -u brawliprout-backup@pre-deploy.service -u brawliprout-offsite.service -n 40 --no-pager
```

## Mise à jour du seul service applicatif

Définir `candidat` avec le SHA complet approuvé et `site` avec le domaine HTTPS sans protocole. Conserver le même projet Compose et le même volume. Contrôler les codes de sortie de chaque étape. Ne pas afficher la configuration complète ni les variables secrètes.

```bash
git fetch origin main &&
test "$(git rev-parse FETCH_HEAD)" = "${candidat:?}" &&
git merge --ff-only "$candidat" &&
compose_prod config --quiet &&
compose_prod build app &&
compose_prod up -d --no-deps app
```

- [ ] Attendre le démarrage, contrôler le montage et les journaux. Attendre 200 sur l’accueil et 404 sur le tableau local. Contrôler aussi les redirections HTTPS et les cookies sécurisés.

```bash
compose_prod ps
test -n "$volume" && test "$(volume_app)" = "$volume"
compose_prod exec -T app printenv BRAWL_UX_V2
compose_prod logs --tail=80 app caddy
curl -sS -o /dev/null -w '%{http_code}\n' "https://${site:?}/"
curl -sS -o /dev/null -w '%{http_code}\n' "https://$site/local/tableau-de-bord"
```

- [ ] Contrôler l’accueil, la connexion de test, la recherche, le compte principal, un autre joueur, les courbes et leurs périodes, les objectifs, favoris, clubs, galerie, modes, cartes, trois PNG, paramètres et droits administrateur. Vérifier la déconnexion. Réserver les opérations destructrices aux comptes de test isolés.
- [ ] Retrouver les données antérieures. Vérifier dans l’administration les dates des collectes joueur et club après leurs échéances configurées, sans modifier les intervalles ni activer de suivi. Contrôler les erreurs et quotas. Vérifier `systemctl list-timers --all brawliprout-backup.timer brawliprout-offsite.timer` et le succès des prochains lots chiffrés et distants. Tester la restauration uniquement en quarantaine.

## Retour rapide de l’interface

Dans le fichier privé `.env` du projet, placer une seule ligne `BRAWL_UX_V2=0`. La clé est transmise par `compose.yaml` à `app`, sans remplacement dans `compose.prod.yaml`. FastAPI la lit à l’import. Un simple redémarrage ne recharge pas l’environnement Compose.

```bash
compose_prod config --quiet &&
compose_prod up -d --no-deps --force-recreate app &&
compose_prod exec -T app printenv BRAWL_UX_V2
```

Attendre `0`, vérifier le même volume, l’ancien en-tête et l’absence de `/static/ux-v2.css` dans le HTML de l’accueil. Répéter les contrôles ci-dessus. Pour revenir en V2, remplacer par `1` et répéter la recréation, vérifier `1` et la navigation V2. Ce commutateur agit sur les gabarits. Les lectures serveur et les corrections partagées restent celles du code installé.

## Retour applicatif complet

Si le problème persiste, confirmer la compatibilité du SHA stable avec les données et le schéma courants, reprendre le SHA conservé et les fichiers Compose actifs. Sauvegarder à nouveau si possible. Vérifier que le dépôt reste propre. Sans toucher à la branche distante, revenir au code stable.

```bash
git switch --detach "${stable:?}" &&
compose_prod config --quiet &&
compose_prod build app &&
compose_prod up -d --no-deps --force-recreate app
```

Contrôler le volume, HTTP, les journaux, les comptes, historiques, collectes et sauvegardes. Documenter le HEAD détaché et revenir sur `main` lors de la prochaine mise à jour approuvée. Ne jamais lancer `down -v`, supprimer le volume, ni restaurer automatiquement une ancienne archive. Une restauration de données est une opération distincte avec risque de perte d’écritures.
