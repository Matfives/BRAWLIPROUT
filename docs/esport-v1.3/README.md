# Esport V1.3 · Coach Center et qualification de la bêta privée

La branche `feature/esport-v1-coach` part de la fusion de [#76](https://github.com/Matfives/BRAWLIPROUT/pull/76) dans `dev` au commit `5cfcae9`. Cette version ne déclenche aucune collecte Esport. Les écrans ci-dessous utilisent des données fictives.

## Premier entraînement

Ouvre **Esport → Mes organisations → ton équipe → Coach Center** avec un compte qui gère l’organisation. Choisis Trophées ou Classé. Commence par une seule idée, par exemple choisir un point de rendez-vous avant de rejouer une carte. Ouvre **Pourquoi ?** puis **Voir les chiffres** pour retrouver le résultat qui a motivé le conseil. Avec très peu de parties, vérifie d’abord les dates et les joueurs présents.

[Mobile](mobile.png) · [Explication ouverte](why.png) · [Aucune partie](empty.png) · [Ordinateur](desktop.png)

![Coach Center sur ordinateur](desktop.png)

Sur téléphone, les filtres restent visibles en haut de la page, les commandes ont une hauteur minimale de 44 pixels CSS et chaque groupe de résultats tient dans une fiche. Les conseils secondaires sont repliés. Le texte accompagne la couleur. Aucun nouveau script, export ou stockage dans le navigateur. Les essais de mise en page ne remplacent pas une séance avec de jeunes utilisateurs.

## Comment les conseils sont calculés

1. `esport_pages` vérifie la session. `esport_analytics.report` revérifie dans SQLite le compte, l’organisation, la permission de gestion et l’appartenance du roster. Même un super-administrateur n’obtient aucun accès implicite au Coach Center. Réponses privées sans cache, sans référent et hors mesure d’audience. Aucun cache de conseil.
2. Le service charge les intervalles historiques et les journaux locaux. Les [règles d’attribution V1.2](../esport-v1.2.md) continuent de s’appliquer. Deux membres au moins doivent jouer du même côté pendant leur appartenance. Les contradictions et les rattachements incertains restent hors bilan. L’écran donne des motifs agrégés sans identité concurrente. Le retrait d’un tag l’écarte aussi des compositions utilisées pour les calculs.
3. Après fermeture de la connexion, les matchs sont regroupés par type, mode, événement, joueur, duo, trio, brawler et couple joueur-brawler. Une partie peut alimenter plusieurs groupes. Le bilan ne la compte qu’une fois. Les choix incomplets n’alimentent pas le tableau des brawlers du joueur concerné. Les résultats décrivent des matchs collectifs. Les sélections mesurent l’expérience observée et ne prouvent ni maîtrise, ni niveau individuel, ni méta communautaire.
4. `esport_advice.recommend` produit, à entrées égales, la même suite de fiches. Chaque fiche porte une action, sa justification, la catégorie, la période, le nombre de décisives, une mesure, un repère, une confiance, une limite et une destination. Le lien garde le filtre et vise la bonne page de 12 lignes ou la section explicative. Le recalcul à chaque ouverture permet de respecter un retrait entre deux pages. Une nouvelle partie peut aussi déplacer une ligne.
5. Le premier conseil traite d’abord le manque de données puis la qualité du suivi. Viennent ensuite les cartes et modes à travailler, une évolution à vérifier, les points forts, puis les pistes plus fragiles et les exercices d’équipe. Une seule piste de chaque sens par dimension. Les groupes aux résultats les plus nets sont privilégiés puis ceux qui ont le plus de parties. À égalité, le tri par libellé et l’ordre de création des fiches stabilisent le résultat. Aucun changement de joueur ou de composition n’est prescrit.

### Repères statistiques

- Le taux est égal aux victoires divisées par les victoires et défaites réunies. Les égalités et inconnues restent visibles. Sous 10 résultats décisifs, aucun diagnostic de performance. De 10 à 29, le volume est faible et la piste exploratoire. De 30 à 99, volume modéré. De 100 à 299, bon volume. Dès 300, volume important.
- Un mode ou une carte entre dans les pistes sous 40 % ou au-dessus de 60 %. On estime une fourchette de Wilson à 95 % avec z = 1,96. Pour p = victoires / n et n décisives, les bornes sont `(p + z²/(2n) ± z√(p(1−p)/n + z²/(4n²))) / (1 + z²/n)`. Même avec 10 victoires sur 10, la borne basse reste proche de 72 %. Cette méthode évite une certitude artificielle aux extrêmes, sans introduire de moyenne externe. La référence de 50 % représente la parité entre victoires et défaites.
- La confiance peut passer à modérée dès 30 décisives et bonne dès 100 si la fourchette exclut 50 % et si aucun avertissement de suivi n’est actif. Une carte et son mode peuvent évoluer en sens opposés. Les deux périmètres sont identifiés. Le modèle ne corrige ni la sélection de nombreux groupes, ni le niveau des adversaires, ni la dépendance entre matchs. Ces fourchettes descriptives ne démontrent aucune cause et ne prédisent aucune victoire.
- La progression compare deux groupes chronologiques de même effectif, datés, en laissant de côté le match central en cas de total impair. Il faut 10 décisives dans chaque groupe. À partir de 15 points d’écart absolu, un conseil invite à comparer les parties. Il reste exploratoire sauf avec au moins 30 décisives par groupe, deux intervalles disjoints et une couverture sans alerte. Le volume de la fiche porte sur les deux groupes réunis.
- Pour chaque taille de groupe, un duo ou trio actuel observé de 1 à 9 fois peut recevoir un exercice de communication. Aucun groupe jamais vu n’est inventé. Dès 10 choix connus par joueur actuel, une activité est proposée selon que le brawler le plus utilisé représente au moins 80 % des choix ou moins. Ces exercices restent prudents.

### Continuité et limites de lecture

Le tableau distingue la date de jeu, la dernière insertion locale visible et la date du calcul. On relève les intervalles d’au moins 48 h sans nouvelle insertion visible quand au moins deux membres étaient présents. Les trois derniers sont datés. Une pause, une importation groupée ou un horodatage absent peuvent expliquer un trou. La base ne conserve pas de preuve de chaque passage du collecteur. On ne déclare donc aucune panne sur ce seul indice.

Un historique tronqué, une lacune détectée, des horodatages manquants, des ambiguïtés ou moins de la moitié des matchs confirmés par plusieurs journaux limitent la confiance. Le détail donne aussi les membres couverts, les entrées sans date, les lignes retenues, les doublons, les exclusions et les choix documentés. Le nombre de matchs jamais reçus reste inconnu.

La fusion décroissante des parcours indexés par tag conserve un seul budget de 6 000 observations et 12 Mio pour les deux types de parties. Plafond individuel de 32 Kio. Si la limite coupe un instant, toutes ses perspectives sont retirées. En cas de troncature, les bornes UTC précises de la fenêtre lue sont affichées, ou l’absence de fenêtre exploitable. Des tranches calendaires successives multiplieraient le coût par requête et rendraient les instantanés incohérents en cas d’écriture. Une extension future devra utiliser des intervalles UTC semi-ouverts, réunir tous les journaux d’un même instant et garder un plafond global. Aucune boucle de rattrapage en V1.3.

Deux analyses simultanées par processus, délai de verrou de 500 ms et interruption des opérations SQL longues après environ 1,5 s. Maximum de 128 intervalles de l’équipe et 25 000 autres intervalles éligibles, avec refus explicite au-delà. Les requêtes d’administration ont aussi un garde-fou de temps SQL.

## Politique de suivi proposée

La collecte existante déduplique les profils principaux et l’éventuel tag historique, exclut les retraits et partage les tâches en vol. Le parcours planifié est séquentiel. Les quatre places simultanées sont partagées entre origines. Profil et journal partent ensemble. En streaming, les départs sont espacés de 200 ms. Après un 429, le délai demandé ou un recul exponentiel plafonné à 900 s ralentit les départs. Le délai configuré s’ajoute à la durée du cycle. Les appels clubs, streaming et recherches doivent garder de la marge.

| Réglage | Effet |
|---|---|
| `BRAWL_ESPORT_BETA=0` ou absent | Supervision en lecture seule, aucune planification supplémentaire |
| `BRAWL_ESPORT_BETA=1` | Simulation des décisions uniquement, aucune transmission au collecteur |
| `BRAWL_ESPORT_CAPACITY=20` | Hypothèse haute pour la bêta privée. De 0 à 20, valeur invalide fermée à zéro |

Une demande appartient à une inscription active. Deux demandes pour le même tag peuvent avoir des réponses différentes. Une seule réservation globale si au moins une est autorisée, hors profils déjà planifiés et retirés. Le départ ou l’archivage enlève la source du calcul. Les demandes déjà couvertes ne nécessitent aucune autorisation. Le plafond anti-abus existant reste de 50 demandes par organisation sur 24 h et 20 par utilisateur sur la fenêtre de limitation des actions.

La fiche administrative accepte autorisation ou refus d’une demande en attente, suspension d’une autorisation, puis réexamen d’une suspension. Le refus clôt cette demande. POST avec session, droits globaux existants, CSRF, confirmation explicite, identité de l’organisation, numéro de révision et transaction immédiate. Une décision périmée ou la dernière place déjà prise produit un conflit. Les consultations et décisions sont auditées par identifiants internes. Aucun accès de modification des rosters n’est ajouté.

Le coût supplémentaire théorique de N tags réservés est de 2N appels par cycle et de 2N × 86 400 / intervalle par jour, arrondi vers le haut. À 900 s et 20 tags, cela donne **40 appels par cycle et 3 840 par jour**, hors reprises et durée du travail. Le coût supplémentaire réel de V1.3 est nul. Aucun quota Supercell n’a été confirmé. Les admissions sont bloquées pendant le délai de reprise, après un cycle en erreur ou trop long, si le plafond est dépassé ou si l’intervalle est inférieur à une seconde. Une place pleine empêche les nouveaux tags. Un tag déjà réservé peut être partagé. Les compteurs de processus peuvent être vides après redémarrage.

### Consentement et arbitrages avant toute collecte future

- **Accord du joueur** — demander l’accord avant inscription et avant suivi. Expliquer simplement visibilité, finalité, durée et retrait. Une demande, un tag, un rôle et une validation administrative ne prouvent aucun accord. Pour les mineurs, faire valider le parcours adapté avec responsable légal lorsque requis. Ne saisir ni âge, ni identité civile, ni justificatif dans les descriptions ou les journaux.
- **Preuve à choisir** — confirmation depuis un compte lié avec révocation autonome, plus traçable mais nécessitant de vérifier le lien au tag, ou contrôle manuel séparé pour le pilote, plus lent et exigeant une procédure de preuve et d’expiration. Sans parcours validé, conserver la simulation.
- **Retrait** — appliquer le mécanisme existant `BRAWL_WITHDRAWN_TAGS` sur les services concernés et vérifier la disparition des vues, des recommandations et du budget. Une suspension de demande ne retire pas un profil principal. Ne pas réactiver une autorisation ancienne après un retrait sans nouveau contrôle. Les archives restent soumises aux règles existantes de conservation et de suppression. Aucun changement de rétention ici.
- **Budget et durée** — choisir un pilote à 5 tags avec paliers 10 puis 20, ou rester à zéro si la marge de charge est insuffisante. Fixer la durée d’accord, le traitement des refus, la révision des autorisations inactives et les seuils d’arrêt avec le produit. Le passage à une collecte réelle exige une évolution distincte du planificateur et une nouvelle qualification.

## Sauvegarde et compatibilité

V1.1 enregistre le rôle actuel et le type d’action sans la valeur historique. À la première transaction Esport V1.3, `migrate` vérifie le schéma et ajoute de façon idempotente `coach_roles`, `coach_admissions` et trois index. Une extension présente mais incomplète bloque la validation. Ni renommage ni réécriture des six tables V1.1. La consultation du Coach Center seule ne migre rien.

L’écriture du rôle, l’événement d’audit et sa valeur sont atomiques. L’identifiant d’audit départage deux changements à la même seconde. Les huit dernières entrées sont présentées au gestionnaire. Les changements effectués avant la migration ou avec une image plus ancienne restent inconnus. Le rôle sportif ne donne aucun droit administratif et ne sert pas à attribuer un résultat.

| Exercice | Résultat attendu |
|---|---|
| Copie brute | Instantané cohérent, accès encore présents, à protéger |
| Restauration standard préparée | Accès temporaires neutralisés, invitations ouvertes révoquées, autorisations simulées suspendues avec révision incrémentée. Rôles et permissions métier conservés |
| Quarantaine préparée | Accès bloqués, propriétaires détachés, organisations privées, délégations, demandes et décisions supprimées. Les instantanés des rôles restent dans la copie isolée |
| Ancienne image | Lecture ordinaire et écritures historiques possibles. Les anciens validateurs de quarantaine refusent les tables Coach |

**Outils à conserver après migration, même en cas de rollback**

- Sur le VPS, conserver la version V1.3 approuvée de `scripts/brawliprout_backup.py` dans `/usr/local/libexec/brawliprout/` et de `app/__init__.py` et `app/sqlite_backup.py` dans son sous-dossier `app/`. Garder une image V1.3 pour les contrôles isolés. Suivre la [procédure OVH](../sauvegardes-ovh.md) et contrôler une copie hors production.
- Sur Windows, garder un checkout V1.3 approuvé indépendant de la version applicative, dont `app/sqlite_backup.py`, `scripts/brawliprout_backup.py`, `scripts/brawliprout_recovery.py` et `requirements-offsite.txt`, Python compatible, age et les clés séparées. Suivre le [plan de reprise](../plan-reprise-activite.md). Ne jamais contourner un refus du validateur en supprimant des tables.

## Mesures et qualification

`python -m scripts.bench_esport` utilise trois journaux synthétiques par partie, cinq lectures simples et trois paires simultanées. Mesures Windows pendant la suite, en millisecondes par rapport, hors HTML.

| Observations en base | Parties retenues | Médiane seule | Médiane à deux | Maximum à deux |
|---:|---:|---:|---:|---:|
| 90 | 30 | 6,1 | 14,0 | 20,6 |
| 1 500 | 500 | 68,1 | 129,1 | 184,8 |
| 6 000 | 2 000 | 260,8 | 421,6 | 617,7 |
| 30 000 | 2 000, lecture partielle | 262,7 | 573,8 | 685,3 |

Aucune mesure sur le VPS. Le test `test_shared_sqlite_load` utilise six tâches synchronisées sur une base temporaire. Rapport de 500 parties, sessions Analytics V3.1, historique du service Discord, vrai collecteur sur transport HTTP fictif, écriture d’archives et sauvegarde avec validation de quarantaine. Deux requêtes HTTP simulées uniquement pour le collecteur. Contrôle d’intégrité final. Cet essai ne reproduit pas tout le trafic de production.

La matrice Docker de `docker-beta.yml` reprend la séquence locale de `scripts/check_esport_rollback.py`. Création sous Discord V1.4 (`ab1dd8e`), Esport V1.1 (`dd80ce8`) ou Esport V1.2 (`5cfcae9`), migration V1.3, écritures avec le code initial, retour à V1.3. Les 12 étapes locales ont réussi. Vérifications du propriétaire, du roster, des rôles inconnus, du favori, de la partie, des clés étrangères et de l’accès au rapport. Les images Docker exécutent les étapes sans réseau sur des volumes temporaires distincts.

### Résultats locaux

| Commande | Résultat |
|---|---|
| `python -m pytest tests -q -rs --tb=short` sous Windows, Python 3.14.7 | 907 réussites dont 18 nouveaux cas Coach, 11 ignorés, 0 échec, 237,60 s |
| `node --test tests/test_insights.cjs tests/test_analytics_script.cjs` | 6 réussites, 0 échec |
| Dans `discord_bot`, `python -W error -m unittest discover -s tests` avec son environnement | 69 réussites, 0 échec |

Les cas ignorés couvrent cinq mesures Discord facultatives, un cas d’intégration bot séparé, Caddy, deux tests de liens symboliques et deux tests systemd. L’unique avertissement de la suite Python concerne l’usage de httpx dans TestClient. Les contrôles Linux et Docker sont rattachés au commit de la PR.

## Recette fonctionnelle avec données fictives

1. Créer sur une base isolée l’organisation privée Éclipse et le roster Équipe première. Ajouter trois titulaires fictifs A0, A1 et A2 avec une entrée antérieure aux parties. Pour les captures, utiliser 114 parties Trophées réparties sur 29 jours, avec trois journaux concordants et des insertions régulières. Prévoir 38 parties par mode, dont 8 victoires en Braquage, 20 en Brawl Ball et 30 en Razzia de gemmes. Vérifier 58 gagnées, 56 perdues, 50,9 %, 114 parties distinctes et un conseil pour le Braquage.
2. Sur un téléphone, demander à un novice de trouver en moins d’une minute quoi essayer au prochain entraînement, puis d’expliquer le conseil avec ses propres mots. Ouvrir la justification, suivre le lien jusqu’à la carte, revenir et changer de période. Vérifier le texte agrandi, le clavier et la navigation tactile. Noter les mots qui demandent une explication.
3. Vérifier le trio, les trois duos et les brawlers par joueur. Passer en Classé sans partie puis ajouter neuf victoires. Aucun diagnostic ferme. Ajouter deux périodes opposées et examiner les groupes datés. Introduire une interruption de 48 h et une partie en conflit. Vérifier les alertes et l’absence de nom concurrent.
4. Inviter puis retirer un administrateur. Tester visiteur, membre sportif, super-administrateur indépendant et membre d’une autre organisation. Aucun de ces profils ne doit voir les conseils privés. Changer de capitaine puis retirer un profil via la configuration de test. Vérifier les rôles inconnus et la disparition des données concernées à la lecture suivante.
5. Avec la simulation coupée, vérifier le refus du POST. Sur l’environnement isolé uniquement, activer la simulation avec une place, demander le même tag depuis deux rosters, puis un second tag. Confirmer les deux premières demandes, vérifier une seule réservation et le refus de la troisième. Suspendre les deux sources, vérifier la place libérée et le journal. Rejouer un formulaire périmé et vérifier le conflit.
6. Refaire une sauvegarde et les deux restaurations isolées. Contrôler les droits, décisions et rôles, puis rejouer la matrice de retour arrière.

## Déploiement progressif proposé

1. Après validation humaine, identifier le commit, les images de départ et de retour, sauvegarder la configuration et créer un lot vérifié. Répéter la restauration sur une copie isolée. Mettre à niveau les outils de sauvegarde et de reprise des deux côtés avant la première écriture V1.3.
2. En préproduction, conserver `BRAWL_ESPORT_BETA=0`. Rejouer la recette et les contrôles d’accès. Vérifier la durée de création de l’index sur l’audit. Tester la simulation uniquement sur des données de test.
3. Après accord, déployer l’application seule avec la simulation coupée et une copie de retour prête. Vérifier connexion, Esport, Analytics, Discord, sauvegardes et cycles. La page Coach est disponible à tous les gestionnaires autorisés. Le paramètre de bêta contrôle uniquement les décisions.
4. Surveiller durant plusieurs cycles les temps de réponse, mémoire, verrous, 503, 429, erreurs et sauvegardes. Suspendre le pilote en cas de dégradation, d’exposition ou de contrôle d’intégrité en échec. Une éventuelle simulation privée doit rester sous supervision humaine. Aucun réglage V1.3 n’active de collecte.

## Retour arrière

1. Remettre le paramètre de simulation à zéro, couper les écritures pendant le changement d’image et prendre une nouvelle sauvegarde vérifiée. Conserver les deux lots et les outils V1.3.
2. Revenir à l’image applicative approuvée avec le même volume si l’intégrité est bonne. Conserver les tables additives. V1.1 et V1.2 ignorent les décisions et n’enregistrent pas les valeurs des rôles. Discord V1.4 ne fournit pas les écrans Esport. Contrôler les règles de retrait et l’authentification.
3. Vérifier une écriture classique, une sauvegarde, Analytics et Discord. Si la base est corrompue, isoler le volume et restaurer sur un nouveau volume selon le plan de reprise, après décision explicite sur la perte éventuelle d’écritures. Éviter de restaurer un lot ancien pour un simple changement de code.
4. Au retour en V1.3, revérifier le schéma, les droits et les demandes avant réouverture. Les rôles sans instantané doivent rester inconnus. Réexaminer toute autorisation potentiellement obsolète.

## Checklist finale

- [x] Accès privés, retraits, déduplication et frontières vérifiés sur fixtures.
- [x] Simulations, révisions, concurrence et sauvegardes vérifiées localement.
- [x] Edge sans interface, tableau de bord, détail joueur et état vide aux largeurs de 320, 375, 390 et 1 366 px. Aucun débordement horizontal constaté. Ouverture des conseils vérifiée.
- [ ] Examiner les contrôles GitHub du commit retenu et les captures.
- [ ] Faire la recette avec des utilisateurs novices sur appareils réels, dont le public visé avec encadrement adapté.
- [ ] Valider le parcours de consentement et retrait, les seuils produit et le budget.
- [ ] Tester sur une copie représentative de la charge du VPS et qualifier la restauration avec les outils retenus.
- [ ] Décider séparément de la fusion, du déploiement et d’un futur suivi réel.
