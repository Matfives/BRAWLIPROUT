# BSTracker · Préparer la migration de domaine

> Le [dossier de finalisation](../finalisation/README.md) actualise les décisions de phase 3, la conservation et le schéma SQLite. Les contrats et durées restent à vérifier avant publication des pages juridiques. Les copies sur ordinateur sont à contrôler indépendamment de toute solution S3.

Version de départ `22dc578`, branche `feature/rebranding-seo`. Préparation locale uniquement. Aucun état de production n’est déduit des exemples. Avant toute intervention, suivre la [procédure A à I et le retour arrière](deploiement.md). Voir aussi les [tests](tests.md), les [réglages DNS, mail et Google](domaines.md) et les [six validations](validation.md).

## Un seul service

Le [proxy](../../../Caddyfile) sert les quatre origines HTTPS sur la même destination `app:8000`. La [configuration de production](../../../compose.prod.yaml) conserve les ports 80 et 443 de Caddy, l’adresse de proxy de confiance, les certificats sur `caddy-data` et `caddy-config`, le réseau isolé et les cookies sécurisés. Aucune publication du port applicatif. `compose.yaml` transmet un nouveau commutateur inactif par défaut. Un seul projet `brawliprout-prod`, un seul service app à un worker, un seul cycle de vie FastAPI avec ses tâches habituelles et le volume existant monté sur `/data`. Base inchangée `/data/battles.sqlite3`. Aucun changement de schéma, de quota, de fréquence, de logique de sauvegarde ou de coût prévu.

| Étape | BRAWL_HOSTNAME | BRAWL_CADDY_ALIASES, séparés par des espaces | BRAWL_PUBLIC_REDIRECTS | BRAWL_SITEMAP_ENABLED |
|---|---|---|---|---|
| E et retour | brawliprout.fr | www.brawliprout.fr bstracker.fr www.bstracker.fr | 0 | 0 |
| G | bstracker.fr | www.bstracker.fr brawliprout.fr www.brawliprout.fr | 1 | 0 |
| H | bstracker.fr | www.bstracker.fr brawliprout.fr www.brawliprout.fr | 1 | 1 |

Noms seuls sans protocole, espaces entre alias, jamais de joker. Recenser d’abord tout autre site ou alias indispensable. Pendant la coexistence, le nouveau domaine sert le même contenu avec canonique historique. Une bascule intermédiaire vers `bstracker.fr` avec les deux commutateurs à 0 est possible. Les URL absolues, aperçus sociaux, liens de marque des emails et canoniques viennent de la configuration de confiance. La restriction des huit pages demeure. Les 301 ne dépendent pas du sitemap.

## Contrat HTTP

L’ancienne règle 308 envoyait tous les chemins des alias vers un autre hôte, y compris les lectures authentifiées OBS. Un client pouvait perdre son autorisation lors du changement d’origine. Caddy termine maintenant le TLS et transmet directement les requêtes à l’application, y compris Authorization. Voir [reverse_proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy) et [HTTPS automatique](https://caddyserver.com/docs/automatic-https).

Sur le port 80, GET et HEAD sans autorisation vers un nom configuré passent en HTTPS sur **le même hôte** par 308. Les chemins OBS `/overlay` et `/overlay/*`, les soumissions et les autres requêtes en clair sont refusés (403). Ne jamais envoyer de secret en HTTP ou dans une requête URL. Un ancien favori HTTP peut donc nécessiter deux étapes, mise en sécurité puis migration. Les liens HTTPS admis ne subissent qu’une 301 vers leur cible finale. Aucun renvoi inverse.

Le [filtre](../../../app/domain_migration.py) ne lit ni la base ni l’API. Il s’exécute avant les contrôleurs. La 301 exige simultanément le commutateur à 1, le domaine principal final configuré, HTTPS, une origine historique ou www autorisée, GET ou HEAD, aucune autorisation et aucun cookie applicatif. Il reconstruit uniquement une URL vers `https://bstracker.fr`. Réponse privée sans stockage, `Vary: Cookie, Authorization`, référent coupé.

| Requête HTTPS | Traitement en G et H |
|---|---|
| Accueil, Clubs, Récaps et cinq guides sans paramètres | 301 sur les trois sources, 200 GET et HEAD sur le domaine final |
| `/joueurs/2abc123`, `/clubs/bpp?days=30` | 301 vers `/joueurs/2ABC123` et `/clubs/BPP?days=30`. Les tags sont publics, sans dièse dans le chemin |
| `/joueurs?tag=…`, `/clubs?tag=…` | Pour un tag strict, destination déjà normalisée afin d’éviter la 303 de recherche. Jours de club limités à 1, 7 ou 30 |
| Statistiques publiques d’un joueur | Trophées, Classé, cartes, modes, brawlers et détails numériques reconnus. Filtres typés par route, dont période, série, mode, format, tri, page et identifiant de brawler |
| Récapitulatif partagé | Seulement tag, type de bilan connu et semaine au format ISO, lundi à partir de 2017 sans dépasser la semaine courante |
| Cookie applicatif, Authorization, POST et autres méthodes, comptes, codes, paramètres, Studio, administration, statiques, robots et sitemap | Aucune 301 interdomaines. Les contrôleurs et refus locaux habituels s’appliquent |
| Recherche libre, carte nommée, coéquipier, retours, clés inconnues, doublons, chemin encodé, plus de 8 champs ou 512 octets de requête | Traitement sur place. Aucune copie brute vers le nouveau domaine. Une erreur conserve son traitement local |

Les profils, fiches, variantes avec paramètres et données privées restent hors index. Une 301 n’atteste pas l’existence du joueur ou du club. Les fiches dynamiques se consultent en GET. Un HEAD vers une fiche peut aboutir à 405 sur la cible sans déclencher de recherche. Aucun GET de vérification automatique des fiches en production. La normalisation des recherches à tag unique remplace l’hypothèse prudente du [plan initial](../phase2/migration.md).

## Sources et comptes

- Garder domaine, DNS, certificats et chemins historiques pendant toute la durée de vie des sources. Le fragment de `/overlay#…` reste dans le navigateur. Le JS appelle `/overlay/state` sur sa propre origine avec Bearer. Aucun relais vers un autre domaine, aucune URL privée à coller dans un terminal, un ticket ou une capture. CSS, JS et logo restent directs. Pas d’analytics sur la source, pas de journal d’accès Uvicorn ou Caddy. Ne pas activer de trace HTTP détaillée.
- Même empreinte en base, mêmes paramètres, objectifs, historiques, quotas, animations et révocations. Une nouvelle source créée depuis le Studio sur le nouvel hôte utilise cette origine. **Ne pas utiliser Régénérer pour tester une source existante.** Un redémarrage applicatif clôture un live actif par sécurité. Attendre la fin de tous les lives avant chaque recréation de l’application.
- Les comptes, secrets, noms de cookies et mécanismes de vérification restent en place. Cookies `__Host-` sécurisés, sans Domain partagé. Finir chaque démarche sur son onglet initial. Sur le nouveau domaine, se reconnecter normalement. Aucune copie de session, aucun transfert de mot de passe, code, CSRF ou jeton.
