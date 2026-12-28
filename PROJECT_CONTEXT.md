# BSTracker — Project context

> Document de transmission pour les développeurs et assistants IA (Codex, ChatGPT). Mise à jour locale du 27 décembre 2026. Ce document synthétise l'historique du projet ; le code, les tests et la configuration réellement présents dans le dépôt restent la source de vérité. Les éléments non vérifiés ne doivent pas être considérés comme implémentés.

## Product UX V2 · 27 décembre 2026 · Branche locale

- Worktree indépendant `bstracker-product-ux-v2`, branche `feature/product-ux-v2` depuis `ef8747c`. [Rapport, inventaire et recette](docs/product-ux-v2/README.md) · [Comparaison des écrans](docs/product-ux-v2/galerie.html). Aucun changement déployé.
- Recherche et favoris sur `/`, identité publique sur `/joueurs/{tag}` et suivi personnel sur `/tableau-de-bord`. Le journal personnel Classé est paginé sur toutes les entrées. Les variations utilisent les dates réelles et le dernier succès complet reste en mémoire.
- Retrait contrôlé au moment de la présentation des données individuelles, y compris les membres et partenaires. Préserver `BRAWL_WITHDRAWN_TAGS` à chaque restauration. Ne jamais transmettre de données brutes au bot. Le rapport détaille les contrôles à répéter avant toute diffusion.
- Un remplacement de profil vérifie en transaction le profil courant, la session Streaming et la source OBS. Les formulaires nécessitant un consentement supplémentaire utilisent une preuve liée à cet état.
- Pas de migration, de changement de fréquence, d’activation Umami ou d’API Discord.

## BSTracker · Candidat local avant lancement

Branche `feature/rebranding-seo`, suite de `f713cbb`, code `9a23178`. Le [dossier final](docs/rebranding/finalisation/README.md) et le [plan progressif](docs/rebranding/phase3/deploiement.md) priment sur les notes historiques ci-dessous. Aucun changement de production. Publication soumise à accord, revue et CI vers dev puis nouvelle revue vers main.

- Pages juridiques préparées et maintenues hors ligne en attendant les vérifications contractuelles, les transferts et les durées. Umami désactivé. Inscription avec confirmation de 15 ans révolus. Retraits à suivre selon le [guide des droits](docs/rebranding/finalisation/droits.md).
- [Conservation](docs/rebranding/finalisation/conservation.md) en simulation seule, sans planification. Inactivité de 12 mois avec au moins 30 jours de préavis. Préserver les administrateurs, les dates inconnues et les historiques partagés. Ne pas activer les modes d’écriture.
- Deux tables approuvées, `retention_accounts` et `retention_players`. Mettre à niveau le validateur sur le VPS et le poste de reprise avant le premier démarrage. Contrôler une copie chiffrée extérieure et sa reprise. Garder les validateurs récents en cas de retour. Démarrer en coexistence avec un volume et un collecteur. Différer les redirections et le sitemap.
- [Recette](docs/rebranding/finalisation/tests.md) de 787 tests Python réussis et 4 ignorés sous Windows. HTTPS local et navigateur contrôlés. Docker, Linux, OBS réel et environnement de production restent à valider.

## Rebranding et SEO · Phase 3 locale

Branche `feature/rebranding-seo`, départ `22dc578`, code `731cfa6`. [Dossier de migration](docs/rebranding/phase3/README.md), [plan A à I et retour arrière](docs/rebranding/phase3/deploiement.md), [DNS, Resend, Zimbra et Google](docs/rebranding/phase3/domaines.md), [recette](docs/rebranding/phase3/tests.md), [questions de validation](docs/rebranding/phase3/validation.md). Aucune intervention sur les domaines, la production ou GitHub. Attendre la validation du propriétaire.

- Caddy accepte les quatre noms HTTPS sur la même application. Un seul collecteur et le volume actuel. Les alias ne redirigent plus globalement. `BRAWL_PUBLIC_REDIRECTS=0` et `BRAWL_SITEMAP_ENABLED=0` par défaut. Conserver brawliprout.fr principal jusqu’à la recette. Ne pas modifier sa zone DNS.
- Sous bstracker.fr principal, la migration optionnelle ne redirige que des GET et HEAD anonymes sur liste fermée. Les huit pages éditoriales acceptent HEAD. Comptes, Studio, Bearer, sources OBS, statiques et POST restent sur leur origine. Reconnexion nécessaire sur le nouveau domaine. Aucun transfert de cookie. Aucun changement de base, sauvegarde, secret, quota ni cadence. Ne pas redémarrer app pendant un live.
- 768 tests réussis, quatre ignorés sous Windows. HTTPS local contrôlé via Caddy et Uvicorn, sans client OBS réel. Docker et validations Linux en attente. Ne pas activer le sitemap avant la bascule effective. Coordonnées et statut proposés à confirmer en privé. Pas de publication des textes juridiques provisoires.

## Rebranding et SEO · Phase 2 locale

Sur `feature/rebranding-seo` à partir de `4825ac5`. La phase 1 est validée graphiquement et fonctionnellement. Le commit applicatif `16a3d3c` conserve le logo. [Dossier SEO](docs/rebranding/phase2/README.md), [matrice](docs/rebranding/phase2/routes.md), [tests](docs/rebranding/phase2/validation.md), [plan de migration et Search Console](docs/rebranding/phase2/migration.md).

- `app/seo.py` autorise uniquement les GET anonymes sans paramètres sur l’accueil, Clubs, Récaps et cinq guides éditoriaux. Les profils individuels et les fiches de club restent hors index. Aucune découverte automatique de tags ni collecte pour le SEO. Les données structurées et les URL absolues dépendent de la configuration de marque.
- Le sitemap reste désactivé par défaut. Une activation future nécessite `BRAWL_SITEMAP_ENABLED=1`, le domaine canonique et la requête sur bstracker.fr. Ne pas l’activer avant validation réelle. Le Caddyfile de phase 2 redirigeait globalement les alias en 308. La phase 3 prépare un traitement distinct de l’ancien hôte pour les sources OBS, le Bearer, les fichiers de rendu et les démarches d’authentification.
- Le domaine bstracker.fr est livré selon le propriétaire. La production est encore sur brawliprout.fr. Aucune intervention sur OVH, les DNS, le proxy ou Search Console. Projets juridiques hors application et [questionnaire](docs/rebranding/phase2/confidentialite.md#questionnaire-de-validation) à compléter. Le crâne du trophée reste à vérifier.
- 762 tests Python réussis, quatre ignorés sur Windows, trois tests Node et 48 rendus publics vérifiés. Aucune modification du schéma, des quotas, des sauvegardes ni des règles de calcul. Attendre la validation de cette phase avant migration, publication ou phase 3.

## Rebranding et SEO · Phase 1 locale

BSTracker, « Joue. Analyse. Progresse. », est la nouvelle identité publique du tracker gratuit et indépendant. Base `origin/dev` à `992f9f1`, avec Streaming V1 intégré. Branche `feature/rebranding-seo`. [Rapport, captures et configuration](docs/rebranding/phase1/README.md), [inventaire](docs/rebranding/phase1/inventaire.md) et [tests](docs/rebranding/phase1/validation.md).

- `app/brand.py` centralise les noms, ressources, domaines de confiance et contact public facultatif `BRAWL_CONTACT_EMAIL`. Compose transmet `BRAWL_HOSTNAME` à l’application. Garder brawliprout.fr tant que le nouveau domaine et la coexistence OBS ne sont pas prêts. Sans domaine configuré, les visuels préfigurent bstracker.fr, les emails renvoient à l’ancien site et aucune canonique n’est émise.
- Identifiants historiques, dépôt, base, services, volumes, cookies, protections, jetons OBS, accès Streaming, sauvegardes et collectes inchangés. Ne pas rediriger globalement les anciennes sources. Servir sur l’ancien hôte la page, ses ressources et le Bearer de même origine. Prévoir une reconnexion sur le nouveau domaine. Conserver l’adresse d’envoi validée.
- Indexation limitée aux entrées anonymes sans paramètres de l’accueil, des clubs et des récapitulatifs. Aucun sitemap. Confirmer les droits relatifs au crâne du trophée, à la marque et au domaine et compléter les informations légales. Une variante graphique indépendante reste proposée hors application.
- Windows, 749 tests Python réussis et 4 ignorés. Edge sur six largeurs, trois formats de bilan et OBS portable avec trois sources sur serveur fictif local. Aucune intervention sur la production ni publication. Attendre la validation de la phase 1 avant les travaux SEO suivants.

## État local du 21 décembre 2026 · Streaming V1

Les trois premières phases sont validées sur la branche locale `feature/streaming-overlays-v1`. La phase 4 prépare la publication depuis `9f7ac8d`. Les changements applicatifs sont dans `4336d74`. Aucun changement distant ni intervention OVH pendant cette phase. Le projet est signalé en production par son propriétaire. La révision, le serveur, les données restaurées et les réglages réellement en service ne sont pas vérifiés depuis ce poste.

- Le Studio gratuit est accessible via `/streaming`. Son réglage initial limite les sessions aux administrateurs. Les modes bêta et vérifiés exigent une adresse vérifiée et un profil principal suivi. Le tag ne constitue pas une preuve de propriété Supercell.
- L’administration conserve `/admin/streaming` et dispose de `/admin/streaming/pilotage`. Une désactivation révoque les liens et clôture les sessions. Les sources OBS ne font que lire un rendu filtré toutes les cinq secondes.
- Un seul processus planificateur. Le suivi normal des profils principaux et du tag historique est configuré à **900 secondes par défaut**. Chaque live a sa propre échéance de 60, 90 ou 120 secondes. Par défaut, dix sessions simultanées et huit heures glissantes sur 24 par compte et par tag. Les limites s'appliquent également aux administrateurs.
- La migration SQLite approuvée conserve les archives, introduit deux index uniques partiels et conserve temporairement des intervalles pseudonymisés pour les comptes supprimés. Les copies sans Streaming ou de phase 2 restent compatibles. Avant déploiement, installer le validateur autonome à jour sur le VPS et le poste de reprise. Après restauration, les sessions sont closes et les URL OBS doivent être recréées.
- La phase 4 pagine les bilans par 25, affiche les places disponibles et protège les sources déjà reconnues sur une IP partagée. Aucun nouveau schéma. Les réglages initiaux restent administrateurs uniquement, dix places, huit heures sur 24, 60 secondes.
- [Rapport de livraison](docs/streaming-v1/phase4/README.md) et [procédure OVH](docs/streaming-v1/phase4/exploitation.md). Windows, 741 tests réussis, quatre ignorés. Essai OBS portable avec trois sources sur serveur fictif local. Aucune mesure de capacité OVH. Avant déploiement, vérifier les jobs Linux, Docker, HTTPS et reprise. Avant ouverture, terminer l’alpha OBS sur le site réel et la bêta sur invitation. Ne pas publier, fusionner ou déployer sans validation.

## 1. Vision du projet

Brawliprout est un tracker de statistiques Brawl Stars, inspiré de Brawlify et Wallstar. Il vise à permettre aux joueurs de suivre leur progression, leurs performances par brawler, mode et carte, leurs trophées et leur prestige, ainsi que leurs performances en classé. L'interface est principalement en français. Le projet est développé par Mathis, étudiant en informatique, avec VS Code, GitHub et Codex. L'objectif est une bêta publique économique, puis des améliorations progressives.

## 2. Architecture et environnement

- Backend Python : FastAPI, Uvicorn.
- Frontend : HTML, CSS, JavaScript.
- Persistance : SQLite ; fichier historique `battles.sqlite3`.
- Source principale : API officielle Brawl Stars (Supercell), appelée côté serveur.
- L'historique fourni par l'API est limité aux dernières parties (environ 25) : l'archivage régulier est indispensable et ne permet pas de reconstituer rétroactivement les parties manquées.
- La clé API doit rester côté serveur ; l'adresse IP publique du serveur doit être autorisée chez Supercell.
- Configuration par `.env` à partir de `.env.example` ; ne jamais versionner les secrets.
- `BRAWL_DB_PATH` permet de configurer le chemin SQLite.
- Développement local sous Windows/PowerShell ; service local déjà utilisé sur `127.0.0.1:8001`.
- Docker Compose préparé au sprint 12.1 : un processus Uvicorn, volume persistant, route `/local` fermée pour la bêta. Vérifier la configuration effective avant déploiement.
- Hébergement cible : VPS Linux OVHcloud, budget initial de 5 à 10 €/mois. Oracle Cloud avait été envisagé mais bloqué par la disponibilité des ressources.

Ne pas inventer les chemins des modules, endpoints, tables ou variables non documentés ici : inspecter le dépôt.

## 3. Fonctionnalités développées au fil des sprints

| Domaine | Fonctionnalités rapportées | État |
|---|---|---|
| MVP | Recherche par tag, profil, cinq dernières parties, bouton Actualiser, gestion des erreurs | Développé |
| Profil | Liste des brawlers, images, trophées individuels, recherche et tri | Développé |
| Collecte | Archivage SQLite des parties, collecte classée | Développé, intervalle configuré par défaut à 900 s |
| Classé | Page dédiée aux performances classées | Développé |
| Modes/cartes | Navigation par mode, détail des cartes, regroupement Survivant Solo/Duo/Trio avec filtre | Développé, intégré à UX V2 |
| Comptes | Connexion/déconnexion, favoris, profil complet pour utilisateur connecté | Développé ; règles exactes à vérifier |
| Évolution | Courbe journalière des trophées, tris par trophées nets et entrées | Développé |
| Prestige | Total prestige, niveau par brawler, tri prestige | Développé selon historique ; vérifier la formule et l'implémentation |
| Bêta | Docker Compose, chemin DB configurable, documentation, persistance | Préparé au sprint 12.1 |

Les fonctionnalités présentes dans la branche comprennent également le suivi du profil principal, l’administration V2, Classé V2, les clubs, les récapitulatifs hebdomadaires, les avatars, la navigation profil-club et UX V2. Les documents de déploiement et de reprise sont dans `docs/`. Leur présence ne prouve pas l’installation effective sur un hôte.

## 4. Comportement produit attendu

- Aucun profil joueur par défaut ne doit être affiché à un visiteur non connecté : privilégier la recherche par tag.
- Ne pas confondre compte utilisateur du site et compte Brawl Stars suivi.
- Un utilisateur doit pouvoir retrouver ses profils favoris et accéder aux statistiques autorisées.
- L’ancien objectif de 10 minutes est historique. `app/config.py` et `compose.yaml` fixent maintenant 900 secondes par défaut entre la fin d’un cycle et le début du suivant. La valeur de `BRAWL_COLLECT_INTERVAL_SECONDS` sur le serveur doit être contrôlée séparément.
- Éviter les collectes en double, respecter les limites de l'API, gérer les erreurs et les indisponibilités, préserver l'historique.
- Les comptes, profils suivis et collecteurs doivent utiliser une persistance cohérente ; vérifier les éventuelles bases distinctes avant de les fusionner.
- Les graphiques d'évolution doivent utiliser une granularité journalière lorsque cela correspond à la vue demandée.
- Les colonnes statistiques doivent être triables dans les deux sens lorsque pertinent.
- Pour le prestige, vérifier la définition métier et les champs disponibles dans l'API ; ne pas inventer une formule.

## 5. Roadmap

### Prochaines étapes

- Après autorisation, publication, CI puis validation opérationnelle de Streaming V1. Garder le Studio fermé aux comptes classiques avant l’alpha et la bêta.
- La commande combinée de dernière collecte et de clôture reste à étudier. L’arrêt immédiat fige le dernier bilan sans appel systématique.

### Pistes historiques à réévaluer selon les fonctions déjà présentes

- Enrichir le profil : nombre de brawlers débloqués par rareté, gadgets, pouvoirs star, hypercharges (exemple d'affichage : 66/108), selon les données disponibles.
- Compléter le suivi de prestige : évolution globale et individuelle, progression vers les objectifs en pourcentage.
- Classement solo : histogramme et statistiques de placement, à définir précisément.
- Étudier la collection de skins et leur rareté ; ne pas promettre une disponibilité via l'API officielle sans vérification.
- Quêtes : reportées en version 2 (décision sprint 10).

Ces points sont des objectifs ou améliorations ; certains peuvent avoir été partiellement livrés depuis. Vérifier avant de développer.

## 6. Archive historique de l’incident OVH au 14 décembre 2026

Les éléments suivants décrivent l’ancien VPS et les informations disponibles à cette date. Ce plan historique ne constitue pas le plan de déploiement actuel. Pour une nouvelle reprise, consulter le [plan de reprise d’activité](docs/plan-reprise-activite.md).

OVH a détecté le 13 décembre 2026 vers 01:26:41 CET une activité réseau sortante anormale : trafic SYN vers de nombreuses IP sur le port 22, environ 42 Kpps et 15 Mbps selon le signalement. Le VPS a été suspendu puis placé en mode rescue. L'origine exacte n'est pas établie ; traiter le système comme potentiellement compromis.

État rapporté le 14 décembre 2026
- Ancien disque monté en lecture seule depuis le rescue.
- Deux bases SQLite retrouvées : production (~2,3 Mo) et import (~652 Ko). Leurs chemins exacts et rôles doivent être confirmés.
- Identifiants root du rescue affichés initialement dans la console, mais perdus ensuite ; aucun nouveau mail reçu à ce stade.
- La récupération effective des fichiers et la remise en ligne ne sont pas confirmées.

### Plan proposé à cette date

1. Récupérer un accès rescue via les procédures officielles OVH et le support si nécessaire.
2. Conserver l'ancien disque en lecture seule. Identifier les fichiers SQLite et éventuels fichiers WAL/SHM associés ; préserver un ensemble cohérent.
3. Exporter les données via un canal sécurisé vers un emplacement local non versionné. Calculer et comparer les SHA-256 des fichiers transférés.
4. Vérifier l'intégrité SQLite sur des copies (`PRAGMA integrity_check;`), le schéma, les volumes et la fraîcheur des données. Ne pas fusionner ou écraser les bases sans comprendre leurs rôles.
5. Reconstruire sur un système Linux propre après accord/procédure OVH. Ne pas restaurer aveuglément les exécutables, services ou configurations de l'ancien système.
6. Révoquer et renouveler les secrets potentiellement exposés : clé Supercell, accès SSH, jetons et secrets applicatifs selon inventaire. Autoriser la nouvelle IP si nécessaire.
7. Déployer depuis une révision Git de confiance ; contrôler les dépendances, les permissions, le pare-feu, l'exposition des ports et les logs. Préférer SSH par clé et un service applicatif non privilégié.
8. Restaurer les données validées dans le volume persistant, tester le service localement, puis rétablir l'accès public après validation de la sécurité et des consignes OVH.
9. Mettre en place des sauvegardes hors VPS, une procédure de restauration testée et une surveillance adaptée.

Ne jamais inscrire dans ce document l'IP, le nom d'hôte réel, les identifiants, les mots de passe, les clés privées ou les données utilisateurs.

## 7. Workflow de développement

- Inspecter d'abord `README`, les fichiers de dépendances, la configuration Compose, les tests et l'état Git.
- Utiliser une branche dédiée pour chaque fonctionnalité ou correctif ; respecter les protections et passer par une pull request si nécessaire.
- Ne pas écraser les modifications locales non commitées.
- Préférer des changements ciblés et compatibles avec l'architecture existante.
- Préserver les données existantes ; toute migration doit être testée et précédée d'une sauvegarde adaptée.
- Tester les cas nominaux, erreurs API, accès non autorisés, données absentes, doublons et redémarrages selon la fonctionnalité.
- Ne jamais commiter `.env`, bases de production, sauvegardes, clés ou logs contenant des secrets. Vérifier `.gitignore`.
- Documenter les commandes réellement nécessaires et les changements de configuration.

Commandes Git génériques (adapter les branches au dépôt réel) :

```powershell
git status
git branch --show-current
git switch -c feature/nom-fonctionnalite
# Après modifications et tests :
git diff
git add <fichiers-concernes>
git commit -m "feat: description de la fonctionnalite"
git push -u origin HEAD
```

Ne pas exécuter de commande destructive, déployer en production ou supprimer une base sans accord explicite. Les commandes de démarrage et de test doivent être déterminées à partir du dépôt, pas devinées.

## 8. Instructions pour une nouvelle session IA

1. Lire ce document puis inspecter le dépôt réel. Identifier la branche, les modifications locales et les fichiers pertinents.
2. Distinguer les faits vérifiés des décisions historiques et des fonctionnalités souhaitées.
3. Expliquer en français, avec les termes techniques appropriés. Fournir des commandes compatibles PowerShell en local et Linux sur le VPS.
4. Pour une tâche de développement, proposer un plan court, modifier uniquement ce qui est nécessaire, exécuter les tests disponibles et signaler les limites.
5. Pour une tâche de production, privilégier la sécurité, l'intégrité des données et la possibilité de restauration.
6. Ne pas demander à Mathis de transmettre une clé API, un mot de passe ou une clé privée dans la conversation.
7. À la fin d'une tâche, résumer les fichiers modifiés, les tests réellement exécutés, les risques restants et les commandes Git utiles.
8. Mettre à jour ce document après une décision importante ou un changement d'architecture, sans y copier de secrets ni de données personnelles.

## 9. Points à confirmer sur l’environnement cible

- SHA réellement déployé, volume monté, proxy effectif et nombre de processus.
- Intervalle de collecte effectif, santé des cycles et consommation API sous charge.
- Version du validateur sur les deux postes et date du dernier lot externe contrôlé.
- Conditions de reprise de l’ancien incident, si une analyse historique est nécessaire.
