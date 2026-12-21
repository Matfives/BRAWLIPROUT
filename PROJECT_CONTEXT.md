# BRAWLIPROUT — Project context

> Document de transmission pour les développeurs et assistants IA (Codex, ChatGPT). Mise à jour locale du 21 décembre 2026. Ce document synthétise l'historique du projet ; le code, les tests et la configuration réellement présents dans le dépôt restent la source de vérité. Les éléments non vérifiés ne doivent pas être considérés comme implémentés.

## État local du 21 décembre 2026 · Streaming V1

La branche `feature/streaming-overlays-v1` contient les trois premières phases. La phase 3 multi-streamers est à valider. La validation finale de mise en service devient la phase 4. Aucune intervention sur OVH dans cette phase. Le contexte historique ci-dessous provient de la version disponible sur main, absente de la branche de départ. Ses hypothèses sur la collecte et l'hébergement ne remplacent pas les constats locaux actuels.

- Le Studio gratuit est accessible via `/streaming`. Son réglage initial limite les sessions aux administrateurs. Les modes bêta et vérifiés exigent une adresse vérifiée et un profil principal suivi. Le tag ne constitue pas une preuve de propriété Supercell.
- L’administration conserve `/admin/streaming` et dispose de `/admin/streaming/pilotage`. Une désactivation révoque les liens et clôture les sessions. Les sources OBS ne font que lire un rendu filtré toutes les cinq secondes.
- Un seul processus planificateur. Le suivi normal des profils principaux et du tag historique est configuré à **900 secondes par défaut**. Chaque live a sa propre échéance de 60, 90 ou 120 secondes. Par défaut, dix sessions simultanées et huit heures glissantes sur 24 par compte et par tag. Les limites s'appliquent également aux administrateurs.
- La migration SQLite approuvée conserve les archives, introduit deux index uniques partiels et conserve temporairement des intervalles pseudonymisés pour les comptes supprimés. Les copies sans Streaming ou de phase 2 restent compatibles. Avant déploiement, installer le validateur autonome à jour sur le VPS et le poste de reprise. Après restauration, les sessions sont closes et les URL OBS doivent être recréées.
- Consulter le [rapport de phase 3](docs/streaming-v1/phase3/README.md) et les [contrôles de reprise](docs/streaming-v1/phase3/sqlite.md). OBS réel, HTTPS, Linux et les tests prolongés relèvent de la phase 4. Ne pas publier, fusionner ou déployer sans validation.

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
| Collecte | Archivage SQLite des parties, collecte classée | Développé ; cadence réelle à vérifier |
| Classé | Page dédiée aux performances classées | Développé |
| Modes/cartes | Navigation par mode, détail des cartes, regroupement Survivant Solo/Duo/Trio avec filtre | Développé ; nouvelle présentation à vérifier |
| Comptes | Connexion/déconnexion, favoris, profil complet pour utilisateur connecté | Développé ; règles exactes à vérifier |
| Évolution | Courbe journalière des trophées, tris par trophées nets et entrées | Développé |
| Prestige | Total prestige, niveau par brawler, tri prestige | Développé selon historique ; vérifier la formule et l'implémentation |
| Bêta | Docker Compose, chemin DB configurable, documentation, persistance | Préparé au sprint 12.1 |

Le projet a atteint 364 tests rapportés à un stade antérieur. Ce nombre n'est pas une garantie de l'état actuel : relancer la suite de tests.

## 4. Comportement produit attendu

- Aucun profil joueur par défaut ne doit être affiché à un visiteur non connecté : privilégier la recherche par tag.
- Ne pas confondre compte utilisateur du site et compte Brawl Stars suivi.
- Un utilisateur doit pouvoir retrouver ses profils favoris et accéder aux statistiques autorisées.
- Le suivi automatique souhaité est une actualisation toutes les 10 minutes pour les comptes suivis. Son existence effective et son mécanisme d'inscription doivent être audités avant toute modification.
- Éviter les collectes en double, respecter les limites de l'API, gérer les erreurs et les indisponibilités, préserver l'historique.
- Les comptes, profils suivis et collecteurs doivent utiliser une persistance cohérente ; vérifier les éventuelles bases distinctes avant de les fusionner.
- Les graphiques d'évolution doivent utiliser une granularité journalière lorsque cela correspond à la vue demandée.
- Les colonnes statistiques doivent être triables dans les deux sens lorsque pertinent.
- Pour le prestige, vérifier la définition métier et les champs disponibles dans l'API ; ne pas inventer une formule.

## 5. Roadmap

### Priorité immédiate — rétablir le service de manière sûre

Voir section incident OVH. Ne pas redémarrer l'ancien système compromis par simple souci de rapidité.

### Prochaines améliorations produit

- Auditer le suivi automatique toutes les 10 minutes : activation par utilisateur, persistance, planification, déduplication et comportement après redémarrage.
- Revoir la page Modes : présentation visuelle avec une image identifiable par mode, navigation claire vers les cartes, filtre Solo/Duo/Trio pour Survivant. Un croquis a été fourni dans une conversation précédente ; le demander si nécessaire pour reproduire précisément le design.
- Page Brawlers : grille d'icônes, disposition souhaitée 3 colonnes, recherche et tri.
- Compléter les statistiques par brawler, carte et mode : winrate, volume de parties, filtres ; afficher les échantillons faibles avec prudence.
- Enrichir le profil : nombre de brawlers débloqués par rareté, gadgets, pouvoirs star, hypercharges (exemple d'affichage : 66/108), selon les données disponibles.
- Compléter le suivi de prestige : évolution globale et individuelle, progression vers les objectifs en pourcentage.
- Classement solo : histogramme et statistiques de placement, à définir précisément.
- Étudier la collection de skins et leur rareté ; ne pas promettre une disponibilité via l'API officielle sans vérification.
- Quêtes : reportées en version 2 (décision sprint 10).

Ces points sont des objectifs ou améliorations ; certains peuvent avoir été partiellement livrés depuis. Vérifier avant de développer.

## 6. Incident OVH — état au 14 décembre 2026

OVH a détecté le 13 décembre 2026 vers 01:26:41 CET une activité réseau sortante anormale : trafic SYN vers de nombreuses IP sur le port 22, environ 42 Kpps et 15 Mbps selon le signalement. Le VPS a été suspendu puis placé en mode rescue. L'origine exacte n'est pas établie ; traiter le système comme potentiellement compromis.

Dernier état rapporté :
- Ancien disque monté en lecture seule depuis le rescue.
- Deux bases SQLite retrouvées : production (~2,3 Mo) et import (~652 Ko). Leurs chemins exacts et rôles doivent être confirmés.
- Identifiants root du rescue affichés initialement dans la console, mais perdus ensuite ; aucun nouveau mail reçu à ce stade.
- La récupération effective des fichiers et la remise en ligne ne sont pas confirmées.

### Plan de reprise recommandé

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

## 9. Points à confirmer dans le dépôt

- URL du dépôt, branche principale et dernier commit déployé.
- Arborescence exacte, endpoints, schéma SQLite et migrations.
- Commandes officielles de lancement et de tests.
- Mécanisme de collecte périodique, fréquence effective et critères de suivi.
- État réel des dernières modifications de la page Modes.
- Configuration de production, domaine, HTTPS, sauvegardes et surveillance.
- État de récupération OVH et des deux bases.
