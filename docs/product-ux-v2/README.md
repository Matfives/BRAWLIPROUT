# BSTracker · Livraison Product UX V2

27 décembre 2026 · Branche locale `feature/product-ux-v2` · [Galerie interactive avant / après](galerie.html)

Le tableau de bord répond d’abord aux questions « Le suivi fonctionne-t-il ? » et « Comment se sont passées mes dernières parties ? ». À 390 px, le titre des dernières parties passe de 2 969 à 641 px par rapport à l’audit. Le raccourci vers le journal classé se trouve à 235 px. La fiche de joueur reste une adresse publique partageable.

## Corrections rattachées à l’audit

| Référence | Ce qui change | Contrôle déterminant |
| --- | --- | --- |
| BST-01 | Filtrage à la lecture des joueurs retirés, y compris les résultats en cache, favoris, comptes, joueurs imbriqués du journal classé, membres, mouvements, classements de club, partenaires, récapitulatifs et Studio. Les archives restent intactes. | Retrait après chargement du club, coéquipier présent dans sept parties, membres actuels et anciens, compte principal indisponible, export et source OBS. |
| BST-02 | Une session en cours et une source OBS émise déclenchent chacune leur propre avertissement. La confirmation couvre les deux situations. | Création de la source puis démarrage du live entre affichage et validation, refus 409, source toujours utilisable, puis remplacement confirmé et révocation. |
| BST-03 | Un seul journal classé personnel ou public, 20 lignes par page. Toutes les lignes filtrées déterminent total et pages. Le tri de la comparaison ne modifie pas la chronologie. | 251 entrées, 13 pages, puis 167 entrées et 9 pages après filtrage. Vérification des listes complètes et de leur ordre. |
| BST-04 | Référence à la borne ou avant, sinon premier relevé complet de la période. Dates et couverture des trophées, du prestige, des clubs et des bilans. | Relevé antérieur de 19 jours, semaine vide, relevés manquants, points futurs, prestige incomplet et rupture de saison ELO. |
| BST-05 | Le suivi configuré, la tentative en cours, les échecs complets ou partiels et le dernier succès sont distingués. L’historique disponible reste consultable. | Succès suivi de deux échecs, ancien succès, redémarrage sans API, premier relevé et collecte en cours. |
| BST-10 | Le taux reste victoires / (victoires + défaites). Volumes décisifs visibles, avertissement sur les petits volumes, moins de mise en avant dans les graphiques. | Cas sans décision, victoires nulles, séries courtes, dénominateurs sur les tableaux et les cartes PNG. |

Les autres demandes du sprint sont classées par parcours ci-dessous. Seuls les identifiants explicitement associés à une correction dans le brief de livraison sont repris.

## Architecture de navigation

**Avant.** L’accueil connecté proposait recherche, état du suivi et favoris. « Mon profil » et « Tableau de bord » ouvraient le même espace, parfois avec une ancre différente. Le menu pouvait proposer de revenir à la fiche déjà ouverte. Les outils d’analyse du joueur se répartissaient entre l’espace personnel et Explorer. Les graphiques précédaient le journal et les accès rapides du Classé arrivaient après la courbe.

**Après.** Une connexion sans destination explicite avec profil principal ouvre le tableau de bord. Le logo y ramène également ce joueur. Un retour validé vers un joueur, un club ou les paramètres reste prioritaire. L’adresse `/` conserve la recherche et `/#favoris` fonctionne avec une liste vide. Sans profil, le tableau de bord explique comment choisir son joueur. La création d’un compte depuis une fiche conserve le tag jusqu’à l’activation.

La barre latérale regroupe les analyses du joueur sélectionné. Explorer donne accès à la recherche, aux clubs et aux favoris. Le menu du compte garde paramètres, administration autorisée et déconnexion. Sur mobile, la barre fixe conserve accueil, trophées, Classé, récaps et menu quand un joueur est sélectionné. La loupe et Ctrl ou Cmd + K ouvrent la recherche. Les mentions « Mes » et « Ses » suivent le joueur affiché dans la navigation. Les actions privées restent dans l’espace du compte.

**Simplifications.** Aucune route publique supprimée. Le profil personnel n’avait pas d’URL autonome à fusionner. Le doublon vers `/tableau-de-bord#profile-title` devient une vraie fiche publique. L’ancre historique reste présente. Retrait du retour vers la fiche courante, du raccourci compte vers le tableau de bord déjà ouvert, du doublon club inconnu / Clubs et des entrées génériques qui renvoyaient à la même recherche sans joueur. Les liens actifs des menus persistent comme repères. Les raccourcis locaux vers une autre section de la page servent au défilement. Les compteurs de parties de la fiche ne conduisent plus à un bilan de modes couvrant une autre période.

### Inventaire des pages et des destinations

Dans le tableau, les statistiques d’un joueur existent sous le préfixe public `/joueurs/{tag}` et dans l’espace du compte sans préfixe. Les anciennes routes `/local` restent conditionnées par leur configuration. Les colonnes indiquent aussi les recouvrements et la décision retenue.

| Page ou famille | Public et objectif | Informations et actions principales | Recouvrement et décision |
| --- | --- | --- | --- |
| `/`, `/joueurs?tag=…` | Tous, trouver un joueur | Aide au tag, recherche, bénéfices du suivi, guides, accès club | Le formulaire rejoint la fiche canonique. L’accueil reste accessible après connexion. |
| `/#favoris` | Compte, retrouver ses amis | Liste privée, état vide, ouvrir ou retirer avec protection CSRF | Évite le détour par la fiche. Retour fixe à l’ancre, sans modifier le suivi. |
| `/joueurs/{tag}` | Tous, identifier le joueur | Profil, rang, club, statistiques publiques, dernières parties, favoris et activation | Le propriétaire retrouve sa progression privée par un lien distinct. Les autres restent dans le périmètre du joueur. |
| `/tableau-de-bord` | Compte ou local, suivre sa progression | Identité, collecte, indicateurs, parties, courbes, objectif, analyses et actualisation | Point d’entrée personnel unique. Premier relevé expliqué, disparition des écarts vides répétés. |
| `/trophees` | Joueur sélectionné, approfondir | Compte ou prestige, période, dates, record, courbe, relevés | Le tableau de bord donne la synthèse. Le détail reste partageable sous le tag public. |
| `/ranked` | Joueur sélectionné, analyser la compétition | Rang et ELO global, filtres, bilan, courbe, brawlers, modes, cartes, partenaires et journal | Raccourcis au début. Les cartes dépendent du mode. Le formulaire replié résume les choix. |
| `/modes` | Joueur sélectionné, choisir un mode | Classement par volume, taux et accès aux cartes | Index global par défaut. Le retour depuis un détail reprend la période, le brawler et le format applicable. |
| `/modes/{mode}`, `/modes/{mode}/carte` | Joueur sélectionné, comparer dans un mode | Sélection des cartes, gains, brawlers et placements Survivant | Fil d’Ariane filtré. Les cartes homonymes gardent leur mode. |
| `/cartes` | Joueur sélectionné, bilan transversal | Modes, cartes, formats, aperçu et comparaison | Maintien des liens historiques et de la vue transversale complémentaire. |
| `/brawlers`, `/brawlers/{id}` | Joueur sélectionné, comparer puis examiner | Tri, recherche, équipement, relevés, matchs, raccourcis Classé et cartes | Conservation du tag et des paramètres de liste. Les raccourcis utilisent 7 j, 30 j ou tout si la période n’est pas proposée. |
| `/objectifs`, `/objectifs/{id}` | Compte ou local, gérer le prestige | Liste, progression, création et retrait par formulaire | Le premier objectif non atteint est rappelé sur le tableau de bord. Aucun objectif privé sur la fiche publique. |
| `/skins`, `/skins/{id}/collection` | Catalogue ouvert, collection personnelle ou locale | Filtrer, voir une illustration, déclarer la possession | Déclarations distinctes des données du jeu. Raccourci depuis le détail personnel. |
| `/clubs`, `/clubs/{code}` | Tous, collectif. Compte pour la gestion | Recherche, favoris, suivi, effectif, classements et mouvements | Le club connu ouvre la fiche. Clubs ouvre la recherche. Retour après connexion limité au code validé et à 1, 7 ou 30 j. |
| `/recaps` | Tous, bilan civil partageable | Type, tag, semaine, carte PNG, copie et partage | Dernière semaine terminée par défaut. Si elle est vide et la courante renseignée, cette dernière est signalée provisoire. Semaine explicite respectée. Erreurs HTML avec statut conservé. |
| `/connexion`, `/inscription`, `/mot-de-passe-oublie`, `/deconnexion` | Visiteur ou compte, authentification | Identification, codes, récupération et sortie | Les retours sont des destinations internes validées. La reprise du club concerne la connexion existante. |
| `/parametres` | Compte, gérer son accès et son suivi | Profil associé, email, sécurité, appareils et suppression | Séparé de la consultation publique et du bilan. |
| `/streaming`, `/streaming/sessions` | Découverte puis comptes habilités | Modèles, configuration, source, live et historique | Le Studio reste autonome. Lecture des sessions filtrée avant pagination. |
| `/overlay`, `/overlay/state` | Source OBS autorisée | Affichage et rafraîchissement | Même contrat. Un retrait ou la révocation du jeton empêche la lecture. |
| `/admin`, `/admin/utilisateurs` | Administration | Vue d’ensemble, recherche, états de comptes | Les projections masquent les identités de joueurs retirés. |
| `/admin/{section}`, `/admin/streaming`, sessions et pilotage | Administration | Tracking, API, données, infrastructure, conservation, audience, Studio, accès et capacité | Outils conservés. Aucun changement de fréquence ou d’activation d’analytics. |
| `/guides/{trophees,classe,brawlers,modes-et-cartes,overlay-obs}` | Tous, apprendre | Explications et liens de découverte | Complètent l’accueil sans répliquer le tableau de bord. |
| `/mentions-legales`, `/confidentialite` | Tous selon configuration | Informations et modalités de retrait | Pied de page conservé. |
| Ressources, aperçus, robots et sitemap | Navigateurs et moteurs | Fichiers statiques, images de carte et de skin, indexation | Hors navigation applicative. Aucune nouvelle exposition des archives. |

## Règles de lecture et limites

- **Mesure de progression.** `select_account_trophy_period` sélectionne le dernier point complet à la borne ou avant, sinon le premier disponible. La comparaison porte sur deux dates distinctes. Les jours absents ne sont pas reconstruits. Les courbes quotidiennes échantillonnent après le calcul. Un seul point ne produit aucun gain. La fiche de prestige distingue le dernier total complet d’un relevé final incomplet. Le tableau de bord masque la variation courante si le total courant est inconnu.
- **Calendrier.** Les indicateurs du haut et la courbe initiale portent sur sept jours glissants. La courbe peut passer à 30 ou 90 jours indépendamment. Les récaps vont du lundi au dimanche à Paris. Les matchs restent dans la semaine et l’éventuel point de référence antérieur conserve sa vraie date. Une semaine vide ne devient pas active à cause d’un point ancien. Les passages de prestige d’un brawler et les ruptures de saison ELO restent des traitements spécifiques. La courbe classée distingue les saisons et le bilan hebdomadaire suspend l’écart ELO lors d’une rupture confirmée.
- **Fraîcheur.** Un succès complet exige le profil, le journal et leurs enregistrements réussis. Une réponse partielle conserve l’heure du succès précédent en mémoire. Après redémarrage, l’heure peut être inconnue. La date d’un changement de trophées ne garantit pas une collecte complète. Le seuil indicatif « Données anciennes » est fixé à deux intervalles configurés. L’attente par défaut est de quinze minutes après un cycle. Le délai par joueur peut être supérieur.
- **Échantillons.** Moins de cinq résultats décisifs déclenche une réserve de lecture sur les taux principaux. La comparaison des taux hebdomadaires et le radar attendent cinq décisions par série. Les résultats restent dans les tableaux. Les classements des récaps conservent leur seuil configurable et le filtre des coéquipiers réguliers conserve sa règle de cinq parties.
- **Tri.** Les choix de comparaison côté serveur sont partageables. Un tri par colonne remplace l’indicateur de tri actif et annonce le sens local. Il s’applique au tableau ouvert, sans modifier l’URL. Un rechargement reprend le tri serveur. Le journal reste chronologique. Les filtres passent dans les liens de pagination. Un changement de mode depuis le tableau écarte une carte incompatible.
- **Coût.** Pas de nouvelle dépendance applicative, migration ou modification du collecteur planifié. La lecture Classé parcourt déjà toute l’archive pour calculer les statistiques. Elle garde les références des lignes filtrées et prépare seulement les 20 entrées de la page pour l’affichage. La pagination ne plafonne pas le nombre de pages. Un très gros historique reste linéaire en temps et mémoire. Le tableau de bord lit aussi un relevé de référence antérieur et les objectifs privés du compte. Aucun test de charge sur le VPS.

## Confidentialité et intégration Discord

1. Normaliser les tags avec `app.config.normalize_tag`, puis appeler `withdrawn` avant tout accès au profil, à un cache ou à un export. Conserver `BRAWL_WITHDRAWN_TAGS` hors des sauvegardes. Une erreur de configuration doit bloquer la publication. Le tag d’un club appartient à un espace distinct.
2. Pour un bilan public, réutiliser `app.weekly.recap`, ses bornes et son filtre de retrait. Pour le Classé, utiliser `read_ranked_report` après validation du joueur principal. Les coéquipiers passent par `player_teammates` et les structures de présentation par `visible_entry`. Pour les clubs, utiliser `roster`, `membership` et `report` à chaque lecture, y compris sur les anciens instantanés.
3. Ne transmettre que les champs publics nécessaires au rendu. Exclure les charges brutes des matchs, instantanés, comptes, favoris, objectifs, collections, données de session, paramètres OBS, jetons et secrets. Les droits d’un compte web ne sont pas ceux d’un serveur Discord.
4. Revalider avant la publication différée et chaque réutilisation d’une image. Prévoir l’invalidation des fichiers générés, la gestion des messages déjà envoyés et un test de retrait entre mise en file et envoi. Tester les équipes mixtes, le meilleur partenaire, les anciens membres et les homonymes.
5. Les archives privées et sauvegardes ne sont pas purgées. Le total officiel d’un club reste une donnée collective, tandis que les membres et classements visibles sont filtrés. Le retrait par tag ne peut identifier chaque mention libre dans une description ou supprimer les copies déjà téléchargées. Les images du site sont générées dans le navigateur à partir de la page rendue. Une page déjà chargée peut rester ouverte après un retrait.

Aucune API interne ni modification du bot. Pour un futur canal de diffusion persistant, traiter la révocation des caches et publications comme un préalable indépendant.

## Recette visuelle

[Comparer les 13 écrans à 390 et 1 280 px](galerie.html) · [Ouvrir les captures brutes](captures/)

| Première vue | Avant | Après |
| --- | --- | --- |
| Tableau de bord | [Mobile](captures/avant-rich-dashboard390.jpg) · [Ordinateur](captures/avant-rich-dashboard1280.jpg) | [Mobile](captures/apres-rich-dashboard390.jpg) · [Ordinateur](captures/apres-rich-dashboard1280.jpg) |
| Classé | [Mobile](captures/avant-rich-ranked390.jpg) · [Ordinateur](captures/avant-rich-ranked1280.jpg) | [Mobile](captures/apres-rich-ranked390.jpg) · [Ordinateur](captures/apres-rich-ranked1280.jpg) |
| Premier relevé | [Mobile](captures/avant-first390.jpg) | [Mobile](captures/apres-first390.jpg) |
| Recherche et favoris | [Mobile](captures/avant-rich-favorites390.jpg) | [Mobile](captures/apres-rich-favorites390.jpg) |
| Club | [Mobile](captures/avant-rich-club390.jpg) | [Mobile](captures/apres-rich-club390.jpg) |

Les mesures sont en pixels CSS depuis le haut du document, au chargement, polices prêtes. Comparaison sur la même famille de fixtures riches. Les trois colonnes « Parties » séparent la mesure historique de l’audit de la nouvelle capture du point de départ. Le seul écart constaté sur cette série est de 23 px à 390 px.

| Largeur | Parties, audit | Parties, avant | Parties, après | Raccourcis Classé, avant → après | Journal Classé, avant → après |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 320 | 3 160 | 3 160 | 661 | 1 888 → 235 | 4 302 → 4 002 |
| 390 | 2 969 | 2 946 | 641 | 1 865 → 235 | 4 016 → 3 699 |
| 430 | 2 926 | 2 926 | 662 | 1 847 → 235 | 3 848 → 3 486 |
| 768 | 2 290 | 2 290 | 617 | 1 451 → 189 | 3 235 → 2 968 |
| 1 280 | 1 840 | 1 840 | 505 | 1 333 → 201 | 2 955 → 3 016 |
| 1 920 | 2 051 | 2 051 | 534 | 1 398 → 207 | 2 824 → 2 878 |

À 390 px, les gains sont de **2 328 px** pour le titre des dernières parties par rapport à l’audit et de **1 630 px** pour les raccourcis du Classé. La première ligne de partie commence à 765 px. Elle peut encore nécessiter un léger défilement sous la barre fixe. Le journal Classé reste après les analyses et descend de 61 et 54 px aux deux largeurs ordinateur. Le lien Journal placé en haut y conduit directement.

Les sélecteurs mesurés sont `#history-title`, `.section-jumps` et `#ranked-recent-title`. Les valeurs correspondent à Edge sans animation, hauteur de 844 px jusqu’à 768 px de large puis 950 px. Les données, les heures et les comptes sont fictifs. L’heure de génération varie entre les deux séries. Aucune mesure sur téléphone physique, Safari, Firefox ou lecteur d’écran.

## Vérifications finales

| Vérification | Résultat |
| --- | --- |
| Suite Python complète, `python -B -m pytest -p no:cacheprovider --tb=short -q -rs` | **798 réussites, 4 tests ignorés, 0 échec, 1 avertissement**, en 281,68 s. OpenSSL fourni par Git dans le PATH du processus de test. |
| Exceptions Windows | Deux contrôles de liens symboliques indisponibles, deux contrôles propres à Linux et systemd. L’avertissement de dépréciation concerne la combinaison Starlette TestClient et httpx. |
| `node --test tests/test_analytics_script.cjs` | 3 réussites, 0 échec. Aucun service de mesure activé. |
| `tests/brand-browser.cjs` | Code de sortie 0, deux origines simulées, contrôle de l’overlay et du récapitulatif. |
| `tests/weekly-browser.cjs` | Code de sortie 0, 3 types × 6 largeurs, vérification des PNG, de la copie et du partage simulé. |
| Rendu de l’application | 66 pages × 6 largeurs avant et après. Sur les 396 rendus finaux, aucun débordement horizontal du document, aucune ancre locale sans cible et aucun lien ou bouton visible sans libellé selon le contrôle automatisé. |
| Liens | 1 875 occurrences de liens et formulaires internes avec chemin absolu, soit 283 destinations et méthodes distinctes reconnues par les routes. En complément, 227 liens GET distincts ouverts sur le jeu riche, dont 3 avec redirection. Aucun échec, aucune boucle ni ancre manquante. |
| Clavier sur les six largeurs | Recherche, fermeture par Échap, menu mobile lorsqu’il est présent, période et dialogue de relevés, raccourcis des parties, filtres repliables, tri, accès au journal et aide au tag. |
| Galerie | 52 vues JPEG décodées, 13 écrans × 2 largeurs × 2 versions. Trois exemples de PNG du site exportés et contrôlés à 1 080 × 1 080 px. |

Les tests utilisent les routes FastAPI, des bases SQLite temporaires, des comptes fictifs, un transport HTTP simulé et des ressources locales. Les fixtures de `docs/ux-v2/phase4/capture.py` ont servi de base. Les pages de démarrage, d’authentification, de recherche et de Studio complètent cette série. Les sorties des scripts navigateur ont été redirigées vers un répertoire temporaire dédié. Le contrôle automatisé des libellés repère les absences de texte, d’attribut de nom et d’alternative d’image. Il ne garantit pas la qualité de chaque nom accessible.

## Points à reprendre

- Vérifier les quatre cas système ignorés sur un environnement Linux compatible. Prévoir une passe tactile sur appareils physiques et une recette avec lecteur d’écran.
- Mesurer mémoire et temps de lecture sur des archives synthétiques plus grandes avant d’envisager une pagination SQL. Préserver le calcul global des filtres, la chronologie et les comparaisons.
- Envisager la persistance du dernier succès par joueur si l’on veut l’afficher après redémarrage. Cette évolution nécessiterait de définir une conservation et de mettre à jour les sauvegardes.
- Le retour au club passe par la connexion d’un compte existant. L’étendre à toute la chaîne d’inscription et de vérification email demanderait de conserver un nouveau contexte dans les challenges.
- Avant une diffusion par Discord, définir le traitement des messages existants et l’invalidation des images. Ne pas considérer les tests web comme une validation de cette intégration.

## Périmètre Git

Le travail est isolé dans `bstracker-product-ux-v2`. La base vérifiée est `ef8747c607c699d2d58796596b8a38969afbd201` (intégration de la PR 65), descendante du `main` local à `70d686b`. Les changements sont répartis entre confidentialité et validation Streaming (`9ed825e`), règles métier (`d516b31`), navigation (`198fda5`), tableau de bord et mobile (`a683242`), puis recette et documentation. Aucun push, aucune PR, fusion ou intervention sur le VPS. Le worktree Discord et le dépôt de départ sont restés distincts.
