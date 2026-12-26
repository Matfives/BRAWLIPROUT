# Phase 3 · Plan de migration à valider

Document historique. La [procédure de phase 3](../phase3/README.md) remplace les hypothèses relatives au proxy et aux redirections. Document de préparation uniquement. Aucun changement de DNS, de proxy ou de propriété Google pendant la phase 2.

## Avant de changer le domaine public

1. Confirmer les droits relatifs au nom et au logo et les textes d’information. Relever la version réellement en service, les réglages sans valeurs secrètes, les volumes, la santé de la collecte et l’existence d’une sauvegarde vérifiée. Valider Linux, Docker et HTTPS en recette.
2. Enregistrer les deux propriétés de domaine dans Google Search Console avec le même compte propriétaire. Une fois autorisé, suivre la [validation DNS de Google](https://support.google.com/webmasters/answer/9008080?hl=fr-fr), vérifier et conserver les preuves de propriété. Inclure les variantes de protocole et de sous-domaines réellement utilisées dans l’inventaire. Exporter le point de départ des pages, requêtes, clics et erreurs par propriété.
3. Vérifier la résolution IPv4 et IPv6 prévue, les certificats et le renouvellement des deux hôtes. Servir la même application avec la même base et un seul planificateur. Garder l’ancien domaine canonique et le sitemap éteint pendant la préparation. Ne pas exposer une copie exploratoire du nouveau site sans contrôle d’accès.
4. Le Caddyfile du dépôt utilise une redirection **308 générale des alias**. L’ancien domaine ne peut pas devenir un simple alias. Préparer en recette un traitement distinct par hôte, méthode et chemin, puis faire valider cette configuration avant toute intervention. Ne jamais journaliser le Bearer ni un lien privé.

## Correspondance cible

Origine historique `https://brawliprout.fr`, destination `https://bstracker.fr`. Pour les URL admises, une seule 301 vers le même chemin final en HTTPS. Les correspondances s’appliquent aux requêtes publiques GET et HEAD après vérification des statuts cibles et du routage HEAD en recette. Aucune redirection applicative interdomaines n’a été installée.

| Ancien chemin | Destination ou traitement futur |
| --- | --- |
| `/`, `/clubs`, `/recaps` anonymes sans paramètres | Même chemin sur le nouveau domaine |
| Les cinq `/guides/…` de la [matrice](routes.md) si déjà accessibles sur l’ancien hôte | Même guide sur le nouveau domaine |
| Liens publics existants de bilan | Conserver seulement les paramètres validés `tag`, `type_bilan`, `semaine` et leur encodage. Conserver noindex |
| Profils, fiches de club et statistiques publiques | Maintenir sur place jusqu’à validation de chaque famille. Préserver ensuite le chemin normalisé et les filtres publics reconnus, par exemple `days` du club. Ne pas rediriger automatiquement une recherche vers un profil et éviter une 301 suivie d’une 303 |
| `/overlay#…`, `/overlay/state`, fichiers `/static/` dont JS, CSS et logo | Répondre directement sur les deux origines, sans redirection. Maintenir les anciens chemins aussi longtemps que des sources les utilisent |
| Authentification, codes, réinitialisation, paramètres, espaces privés, POST, actions, Studio et administration | Conserver le parcours sur son origine. Ne jamais retransmettre de cookie, de corps, de code ou d’autorisation vers un autre hôte |
| Paramètres inconnus, messages de retour, erreurs et URL disparues | Ne pas relayer de requête brute. Garder le traitement local, y compris les 404. Aucune redirection de masse vers l’accueil |
| `/robots.txt`, `/sitemap.xml` | Servir directement par origine. Seul le nouvel hôte validé annonce le sitemap actif |

Le fragment OBS reste invisible au serveur. L’exception porte donc sur **toutes** les requêtes `/overlay`. La lecture de l’état refuse explicitement les redirections. Tester deux clients OBS et la révocation avec un jeton de recette, les ressources, le rendu transparent et les erreurs transitoires. Ne jamais régénérer les jetons existants pour la migration. Terminer les démarches de compte déjà engagées sur l’ancien hôte. Prévenir les utilisateurs de la reconnexion sur le nouveau domaine.

## Bascule et suivi

- Vérifier le routage à sens unique et les chemins avec ou sans barre finale, la conservation des filtres admis, l’absence de boucles, de chaînes et de duplication des appels API. Vérifier aussi les liens partagés, les parcours sans JavaScript et le nom de domaine dans les emails. Conserver l’adresse d’envoi vérifiée.
- Une fois prêt, aligner `BRAWL_HOSTNAME=bstracker.fr`, les canoniques, les signatures et Open Graph. Vérifier l’URL préférée par inspection des huit réponses anonymes. Le nom d’hôte est partagé avec le proxy. Ce changement exige une configuration de coexistence préalablement validée.
- Après contrôle réel du domaine et des 200, autoriser séparément `BRAWL_SITEMAP_ENABLED=1` et recréer le processus applicatif avec l’environnement mis à jour. Contrôler robots, XML, liens absolus, cache et exclusion des fiches. Soumettre `https://bstracker.fr/sitemap.xml` sur la nouvelle propriété. Laisser le réglage à 0 en préproduction.
- Une fois la migration publique effective, vérifier l’éligibilité de la propriété entière puis utiliser [Changement d’adresse](https://support.google.com/webmasters/answer/9370220?hl=fr) depuis l’ancien site. Si seule une partie des pages a migré, reporter la déclaration. Suivre les [conseils Google sur les déménagements](https://developers.google.com/search/docs/crawling-indexing/site-move-with-url-changes) et maintenir les redirections au moins un an, plus longtemps si les anciens liens restent utilisés.
- Surveiller quotidiennement au démarrage puis chaque semaine les 404, 5xx, erreurs de certificat, état des sources et de la collecte, canoniques retenues, indexation, doublons, clics et impressions des deux propriétés. Ne pas agréger les erreurs avec des identifiants de joueurs. Contrôler aussi les aperçus sociaux en tenant compte des caches.
- En cas d’incident, suspendre l’annonce du sitemap, rétablir les lectures directes et la configuration de référence, sans redirection inverse en boucle. Une 301 peut rester en cache. Corriger la cause et confirmer les deux origines avant reprise. Aucune restauration SQLite n’est requise pour le SEO.
