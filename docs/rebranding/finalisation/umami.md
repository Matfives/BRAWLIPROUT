# Mesure d’audience et sécurité

Le propriétaire a signalé un incident postérieur à l’installation. Aucun lien de causalité n’est établi. Préserver les preuves, vérifier le périmètre, les accès et les données exposées. Si une violation de données personnelles est identifiée, la documenter. Selon le risque, vérifier les obligations de notification à l’autorité dans les 72 heures après en avoir pris connaissance si possible, et d’information des personnes en cas de risque élevé. Voir [CNIL, violations de données](https://www.cnil.fr/fr/violations-de-donnees-personnelles-les-regles-suivre).

## Ce que montre le dépôt

- `app/analytics.py` exige le drapeau explicite `BRAWL_UMAMI_ENABLED=1`. Le défaut 0 prévaut même si les anciennes valeurs website et domaines existent. Garder les anciennes valeurs applicatives vides également pour éviter la reprise du suivi par un ancien code.
- En mode désactivé, aucun élément de chargement dans le gabarit commun, `/static/analytics.js` répond 404, le JS exige lui-même le signal d’activation et le lien Cloud est absent de la section admin. Les pages légales, espaces privés et OBS restent exclus. La CSP de l’overlay limite les connexions à sa propre origine. Les pages courantes n’ont pas de CSP globale assurant ce blocage. Refaire la recette des en-têtes réellement servis.
- La version historique utilisait un script Cloud. Aucun service ou port Umami, proxy dédié, base d’audience ou sous-domaine d’audience n’est défini dans les Compose et Caddyfile du dépôt. `/admin/umami` reste une vue privée d’état. Les compteurs de collecte, de disponibilité, d’API et de comptes fonctionnent indépendamment. Les images du jeu peuvent utiliser un CDN hors des pages de démonstration contrôlées.

## Contrôle différé sur le VPS

Uniquement après accord, sans copier les secrets ou les journaux. Ne pas afficher tout le résultat de docker inspect ou compose config. Depuis le répertoire du projet standard après vérification des éventuelles surcharges.

```bash
sudo docker compose ls
sudo docker ps -a --format '{{.Names}} {{.Image}} {{.Ports}}'
sudo docker compose -p brawliprout-prod -f compose.yaml -f compose.prod.yaml config --services
sudo ss -lntup
sudo systemctl list-unit-files '*umami*'
sudo grep -ilE 'umami|analytics' Caddyfile /etc/caddy/Caddyfile 2>/dev/null || true
```

Vérifier dans les zones autoritaires et la configuration active de Caddy les éventuels noms d’audience, y compris les noms personnalisés. Ne modifier aucun DNS. Ne pas confondre un service partagé et une installation dédiée. Si seule l’offre Cloud est présente, rien à arrêter sur Docker. Dans le gestionnaire, inventorier les accès, liens partagés, rapports et durées. Restreindre les accès après autorisation. Aucun effacement de données historiques.

En présence d’un service local dédié identifié sans ambiguïté et après validation de l’impact, conserver sa configuration et ses volumes. Dans une fenêtre autorisée uniquement, saisir le projet, le fichier et le service précisément relevés, jamais une base ou un proxy partagé.

```bash
read -r -p 'Projet dédié vérifié ' project
read -r -p 'Chemin absolu du Compose dédié ' file
read -r -p 'Service de mesure dédié ' service
test -n "$project" && test -f "$file" && test -n "$service" || exit 1
test "$project" != brawliprout-prod || exit 1
sudo docker compose -p "$project" -f "$file" config --services | grep -Fx -- "$service" || exit 1
sudo docker compose -p "$project" -f "$file" stop "$service"
sudo docker compose -p "$project" -f "$file" ps -a
```

Pour une unité systemd autonome confirmée, utiliser `sudo systemctl disable --now NOM_CONFIRME.service` seulement après remplacement du nom et accord. Vérifier l’absence de redémarrage par un orchestrateur, retirer la publication ou route dédiée uniquement lors d’un changement autorisé, vérifier les ports après redémarrage. Ne jamais arrêter le projet entier ni retirer les volumes.

Pour l’application, garder `BRAWL_UMAMI_ENABLED=0`, `BRAWL_UMAMI_WEBSITE_ID=`, `BRAWL_UMAMI_DOMAINS=` dans la configuration approuvée. Le changement s’applique au renouvellement du conteneur app du plan de coexistence. Contrôler dans un navigateur neuf sans bloqueur puis dans l’ancien profil après rechargement complet, sur les deux domaines. Vérifier les requêtes de script, fetch et beacon ainsi que le 404 du script local. Une ancienne page déjà ouverte peut encore exécuter son ancien code.

Documenter la conservation éventuelle des données historiques, leur emplacement et la date de réexamen. Décider ultérieurement de leur suppression avec accord explicite et hors conservation de preuve. Une réactivation exige une nouvelle décision, revue de sécurité, durée définie, mise à jour des textes et vérification du consentement ou de l’[exemption de mesure d’audience](https://cnil.fr/fr/cookies-solutions-pour-les-outils-de-mesure-daudience). Ne pas réactiver par simple restauration d’un ancien fichier.
