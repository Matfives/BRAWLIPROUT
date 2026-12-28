# Esport V1.1 — Organisations, rosters et supervision

## Guide utilisateur

Dans **Outils → Esport**, consulte les organisations publiques. Sur mobile, ouvre **Menu**. Connecte-toi puis choisis **Créer une organisation**. Aucun club ni profil principal n’est requis. Le site attribue un identifiant stable et affiche un emblème générique. Il accepte quatre liens HTTPS au maximum, sans identifiants ni port. Il ne télécharge rien à ces adresses.

1. Choisis un nom et la visibilité. Renseigne éventuellement la région, la description et les liens sociaux. Évite les informations personnelles dans les champs libres.
2. Dans **Mes organisations**, ouvre la fiche puis **Ajouter un roster**. Donne-lui un nom distinct et éventuellement une catégorie. Organisation et roster sont privés par défaut. Les deux doivent être publics et ouverts pour apparaître aux visiteurs.
3. Dans le roster, ouvre **Ajouter un membre**. Utilise le tag avec ou sans `#`, ou un pseudo seul pour un coach sans tag. Un même joueur peut figurer dans plusieurs rosters. Le tag ne prouve ni l’identité ni l’appartenance. Les pseudos, trophées, niveaux de prestige, icônes et rangs proviennent des données déjà disponibles dans le collecteur. Le cache peut être vide après redémarrage.
4. Sous **Gérer ce membre**, modifie son rôle, demande le suivi ou confirme son retrait. Le retrait ferme l’intervalle d’appartenance et la demande associée. La demande reste en attente sans budget de collecte Esport. Le statut de suivi est réservé aux gestionnaires et à la supervision.
5. Le propriétaire invite un compte par son pseudo BSTracker. Le destinataire retrouve l’invitation dans **Mes organisations** et doit l’accepter dans les sept jours. Le propriétaire peut la révoquer ou retirer une délégation. Aucune adresse de compte ni lien porteur de droits n’est transmis.
6. L’archivage fige la composition. Celui de l’organisation archive aussi ses rosters et révoque les invitations ouvertes. Les gestionnaires gardent une consultation privée. V1.1 ne permet ni réouverture ni effacement définitif.

## Autorisations

| Capacité | Visiteur ou compte tiers | Gestionnaire délégué | Propriétaire | Administrateur global seul |
|---|---|---|---|---|
| Consulter une organisation et ses rosters publics | Oui | Oui | Oui | Oui |
| Consulter les rosters privés ou archivés | Non | Dans son organisation | Dans son organisation | Via /admin/esport uniquement |
| Créer une organisation | Compte connecté | Oui | Oui | Comme tout compte |
| Gérer les rosters, membres et demandes | Non | Oui | Oui | Non |
| Modifier ou archiver l’organisation, gérer les accès | Non | Non | Oui | Non |
| Consulter les comptes responsables, les compteurs globaux et les appartenances croisées | Non | Non | Uniquement les accès de son organisation | Oui |

Les droits s’additionnent uniquement si le compte détient effectivement chaque autorisation. Les rôles capitaine, titulaire, remplaçant et coach ne confèrent aucun droit. La suppression d’un compte propriétaire met son identifiant à NULL. L’organisation devient inaccessible hors supervision, y compris si SQLite réutilise l’identifiant. Les invitations correspondantes ne sont plus acceptables. Aucun transfert de propriété automatique.

## Supervision

Ouvrir **Administration → Esport**. Le routeur impose `require_admin`, puis le service vérifie de nouveau le droit existant de `brawliprout_admins` et la session dans la transaction. Aucun indicateur de super-administration supplémentaire.

- Recherche par nom, slug, pseudo du propriétaire ou tag exact avec `#`. Les filtres de visibilité et d’état se combinent. Les pages de 20 éléments conservent les critères en POST avec CSRF. Les compteurs restent globaux.
- **Inactive** désigne une organisation ouverte sans modification depuis 30 jours. Les lectures ne changent pas ce délai. **À vérifier** signale un propriétaire supprimé, ou une organisation ouverte sans roster actif ou sans joueur visible. Une organisation récente encore vide peut donc apparaître ici.
- Le détail inclut les administrateurs, tous les rosters, les compositions figées, les rôles et les demandes. Le bouton **Multiple** recherche les organisations contenant le tag, archives comprises. Le nombre d’appartenances et les joueurs uniques ne comptent que les rosters actifs. Le staff sans tag en est exclu.
- Le coût réel ajouté au collecteur est nul. Le potentiel compte une seule fois chaque tag demandé encore non planifié, même pour plusieurs rosters. Un cycle ordinaire peut demander un profil et un journal par tag. Les limitations Supercell et les reprises empêchent d’en déduire une garantie de débit. Aucun plafond global de tags n’existe dans la planification actuelle. Les quotas Streaming restent distincts.
- Les demandes sont horodatées sur chaque appartenance. Un tag devenu principal ou historique est couvert et sort du potentiel. Il peut revenir en attente si sa planification cesse. Une sortie ou un archivage le retire du potentiel. Les retraits opérationnels restent exclus des vues, des recherches par appartenance et des agrégats, même pour l’administrateur.
- L’audit SQLite enregistre l’acteur, l’organisation, le type d’événement, l’horodatage et, selon l’action, un identifiant cible. Chaque page de résultats enregistre `admin_list` et les `admin_summary` affichés. Chaque fiche enregistre `admin_detail`, y compris quand une organisation publique contient des rosters privés. Toute écriture métier autorisée, dont les retraits, révocations et archivages, est journalisée dans sa transaction. Aucune action de modération globale, usurpation ou suppression n’est exposée. Un audit indisponible bloque la consultation. Pas de tag, adresse, recherche, jeton ou texte libre dans ces événements.

## Architecture et relations

FastAPI expose les parcours dans `app/esport_pages.py` et les deux routes de supervision dans `app/admin_pages.py`. Les services `esport.py`, `esport_views.py` et `esport_admin.py` isolent les écritures, la présentation et la supervision. Le site conserve Jinja, son thème et les filtres locaux de date. Aucune tâche planifiée supplémentaire.

```mermaid
erDiagram
    brawliprout_accounts o|--o{ esport_organizations : possede
    brawliprout_accounts ||--o{ esport_admins : gere
    esport_organizations ||--o{ esport_admins : delegue
    brawliprout_accounts ||--o{ esport_invites : recoit
    esport_organizations ||--o{ esport_invites : invite
    esport_organizations ||--o{ esport_rosters : regroupe
    esport_rosters ||--o{ esport_members : historise
    brawliprout_accounts o|--o{ esport_audit : consulte
    esport_organizations o|--o{ esport_audit : concerne
```

La première mutation ou consultation globale initialise les six tables et huit index sous `BEGIN IMMEDIATE`. Les lectures publiques n’installent rien. Le schéma SQLite demeure facultatif pour les anciennes bases. Sa présence partielle entraîne un refus. Le service vérifie la session, le rattachement du roster à l’organisation puis celui du membre au roster. Des index uniques partiels protègent les appartenances ouvertes et les invitations en cours. Les délégations et invitations du destinataire disparaissent avec son compte. Les références d’acteur dans l’audit sont neutralisées par clé étrangère.

**Garde-fous V1.1 à réévaluer** — 50 rosters par organisation, archives comprises, 50 membres simultanés par roster et 50 demandes par organisation sur 24 h glissantes, sorties et retraits inclus pour empêcher le contournement. Le compteur présenté masque les profils retirés. Par compte et par fenêtre de 15 minutes, 120 tentatives d’écriture dont au maximum cinq créations d’organisation, quinze invitations et vingt demandes. Les tentatives infructueuses consomment ce budget. Une limitation répond en 429.

Pages sans cache, sans référencement ni Umami. Les champs passent par le lecteur de formulaires limité à 4 Kio, la validation CSRF de session, des requêtes paramétrées et l’échappement Jinja. Les liens sont revérifiés à la lecture. Les règles de retrait s’appuient sur `BRAWL_WITHDRAWN_TAGS`, indépendamment de la sauvegarde. Les champs éditoriaux libres ne sont pas un mécanisme d’identification et peuvent nécessiter une modération humaine. Définir avec le produit la durée de conservation des événements et des anciennes appartenances avant une exploitation durable.

## Sauvegarde, déploiement et retour arrière

| Situation | Comportement vérifié ou attendu |
|---|---|
| Base historique sans Esport | Validée avant et après initialisation, comptes et parties conservés |
| Copie avec organisations | Vérification standard et quarantaine avec contrôle des définitions SQL, index, intégrité et clés étrangères |
| Index unique manquant | Rejet dans les deux modes |
| Restauration standard préparée | Sessions supprimées, invitations ouvertes révoquées, appartenances, propriétaires et délégations conservés à la date du lot |
| Quarantaine préparée | Mesures standard, délégations supprimées, propriétaires détachés, organisations privées et demandes neutralisées |
| Code antérieur ab1dd8e | Validation ordinaire et écritures historiques possibles sur fixture migrée. Quarantaine refusée pour table inconnue. Les anciens outils ignorent les invitations |

La copie brute par `python -m app.sqlite_backup` ne neutralise aucun accès. Utiliser la [procédure de sauvegarde et de restauration](sauvegardes-ovh.md) et la [reprise en quarantaine](plan-reprise-activite.md). Le module autonome `app/sqlite_backup.py` porte aussi les définitions Esport pour le validateur installé sur l’hôte.

1. Après validation de la PR et des jobs Linux, préparer une sauvegarde pré-déploiement vérifiée, une copie isolée pour l’essai de restauration et conserver la référence de l’image précédente. Vérifier la liste de retrait externe. Ne jamais travailler directement sur le volume actif pour un essai.
2. Mettre à niveau le validateur de l’hôte et les outils de récupération avant la première écriture Esport. Suivre le [guide de déploiement](deploiement-ovh.md) avec l’image validée. Aucun changement de secret, de collecteur ni de bot.
3. Contrôler les accès anonymes et administratifs, l’absence d’erreur de migration, les cycles du collecteur et une nouvelle sauvegarde. Restaurer une copie dans un volume isolé via la procédure de préparation. Vérifier les délégations et les retraits postérieurs au lot avant réouverture. Une restauration standard peut rétablir des droits ou des données historiques.
4. En cas de retour arrière, suspendre les écritures et conserver aussi un lot vérifié de l’état migré. Tester le retour de l’application précédente sur une copie. Conserver les outils de sauvegarde et de reprise V1.1. Ne retirer aucune table. Une restauration du lot antérieur ferait perdre les écritures intermédiaires et nécessite une décision explicite et une réconciliation. Pour revenir en V1.1, contrôler à nouveau les clés étrangères et les propriétaires absents.
5. Le job Docker `esport-rollback` reconstruit les deux versions et exécute `scripts/check_esport_rollback.py` sans réseau sur une base fictive. L’essai local avec les sources des deux versions couvre la migration, l’authentification, les favoris, les parties et le retour en V1.1. Il ne certifie pas l’image de production.

## Proposition V1.2

1. **Attribution des parties.** Partir des intervalles UTC semi-ouverts de `app/esport_history.py`. Définir le nombre minimal de titulaires présents par mode, le traitement des remplaçants, du staff, des adversaires et des joueurs communs à deux rosters. Conserver une catégorie ambiguë et exclure les données manquantes. Un tag déclaré seul ne justifie aucune attribution. Historiser les changements de rôle avant toute analyse rétrospective par rôle.
2. **Déduplication.** Lire une fenêtre bornée dans l’archive locale via les clés temporelles par tag. Comparer les ensembles de coéquipiers, l’instant UTC, l’événement et le mode, puis vérifier les adversaires et la cohérence du résultat. La clé candidate du service ne suffit pas à valider un match. Tester les perspectives inversées, doublons, collisions, retraits et compositions partielles. Exclure les conflits des agrégats.
3. **Restitution.** Raccorder le contrat `RosterStatistics` aux mesures individuelles puis collectives, sans nouveau collecteur. Publier d’abord un aperçu privé avec période, taille d’échantillon, couverture et exclusions. Mesurer la latence et l’occupation des verrous sur des archives synthétiques volumineuses.
4. **Décisions produit.** Valider le budget global de tags et les conditions de consentement avant toute activation de demande. Définir les règles de réattribution des organisations orphelines, d’expiration des demandes et de purge de l’audit. Ne pas ouvrir de modification globale sans validation spécifique.

## Qualification locale

Sous Windows avec Python 3.14.7, `python -m pytest tests -q -rs` a donné **862 réussites, 11 tests ignorés, zéro échec** en 195,76 s. Le seul avertissement porte sur l’usage de httpx dans TestClient. Les 11 cas concernent cinq mesures Discord facultatives, un environnement d’intégration bot séparé, Caddy, deux cas de liens symboliques et deux contrôles systemd. Aucun test désactivé pour ce sprint. Le premier essai sous sandbox refusait les liens physiques des sauvegardes. La suite a été rejouée avec les permissions Windows natives et OpenSSL.

- 12 tests dans `tests/test_esport.py`, dont accès croisés et révocations, faux rôles, invitations concurrentes, visibilité, CSRF, XSS, liens invalides, recherche paramétrée, quotas, historique, audit indisponible, migration et deux modes de restauration. Le lot ciblé avec administration, confidentialité et navigation donne 37 réussites.
- Six tests Node Analytics et 69 tests unitaires hors ligne du bot réussis. Aucune modification du bot. Les tests de navigateur utilisent des pages rendues avec des comptes fictifs, les requêtes interceptées et Edge sans interface. Pas de débordement horizontal du document à 375 et 1 366 px sur la liste personnelle, la création, l’organisation, le roster et les deux vues globales.
- Mesure indicative sur SQLite local, 1 000 organisations, 1 000 rosters et 9 991 appartenances actives. Cinq consultations du service, journalisation incluse, hors HTTP et rendu. Liste globale de 41,2 à 42,6 ms, médiane 42,1 ms. Détail d’une organisation à un membre de 12,5 à 15,2 ms, médiane 13,2 ms. La liste agrège les appartenances actives et la transaction d’audit peut retarder d’autres écritures. Refaire la mesure sur de gros rosters et en accès concurrents avant extrapolation.
- Docker, Linux, Caddy et les services distants ne font pas partie de cette recette locale. Le job Analytics Linux exécute la suite du site. Les jobs de validation Docker couvrent la reprise, y compris le scénario de retour à la version précédente pour cette branche. Le workflow Discord conserve ses déclencheurs habituels.
