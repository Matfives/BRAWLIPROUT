# Brawliprout · UX V2 · phase 5

Branche locale `feature/ux-visual-v2` · référence `aa68e8b` · code applicatif `3ca987b`.

**Recommandation** — proposer cette version à la revue sur GitHub après accord. Le passage en production reste conditionné aux contrôles Linux, Docker et HTTPS des deux PR et aux vérifications d’exploitation. Aucun envoi, aucune fusion et aucune action sur OVH pendant cette phase.

[Résultats et reproduction des tests](tests.md) · [Performances et données brutes](mesures.md) · [Publication, déploiement et retours arrière](publication.md)

## Revue graphique

Les captures proviennent des gabarits FastAPI de la phase 4 et du candidat sur des profils synthétiques. Les horloges diffèrent. Les visuels locaux utilisent les ressources déjà présentes dans le projet. Aucun compte réel, journal de production ou courriel réel.

| Vue | Ordinateur 1280 px | Mobile émulé 390 px |
|---|---|---|
| Galerie compacte | [Avant](captures/avant-rich-roster-1280.jpg) · [Après](captures/apres-rich-roster-1280.jpg) | [Avant](captures/avant-rich-roster-390.jpg) · [Après](captures/apres-rich-roster-390.jpg) |
| Cartes | [Avant](captures/avant-rich-maps-1280.jpg) · [Après](captures/apres-rich-maps-1280.jpg) | [Avant](captures/avant-rich-maps-390.jpg) · [Après](captures/apres-rich-maps-390.jpg) |
| Classement des modes | [Avant](captures/avant-rich-modes-1280.jpg) · [Après](captures/apres-rich-modes-1280.jpg) | [Avant](captures/avant-rich-modes-390.jpg) · [Après](captures/apres-rich-modes-390.jpg) |
| Club et couverture | [Avant](captures/avant-rich-club-1280.jpg) · [Après](captures/apres-rich-club-1280.jpg) | [Avant](captures/avant-rich-club-390.jpg) · [Après](captures/apres-rich-club-390.jpg) |
| Club vide | [Avant](captures/avant-empty-club-1280.jpg) · [Après](captures/apres-empty-club-1280.jpg) | [Avant](captures/avant-empty-club-390.jpg) · [Après](captures/apres-empty-club-390.jpg) |
| Trophées | [Avant](captures/avant-rich-trophies-1280.jpg) · [Après](captures/apres-rich-trophies-1280.jpg) | [Avant](captures/avant-rich-trophies-390.jpg) · [Après](captures/apres-rich-trophies-390.jpg) |
| Galerie détaillée | [Afficher](captures/detail-gallery-1280.jpg) | [Afficher](captures/detail-gallery-390.jpg) |

![Galerie compacte et filtres](captures/apres-rich-roster-1280.jpg)

## Fonctionnalités terminées et finition

- **Galerie** — une à quatre colonnes selon l’espace disponible. Le mode compact affiche trophées, niveau, équipements connus, prestige et progression sur sept jours. Toute la carte ouvre la fiche. Le mode détaillé ajoute les séries et le lien explicite. La préférence de densité seule reste dans le stockage local. Les deux modes fonctionnent aussi lorsque ce stockage est bloqué pendant la session courante.
- **Recherche et tri** — le filtre local accepte les noms affichés et ceux du profil, accents et apostrophes normalisés. Les raretés proposées correspondent aux identifiants reconnus dans le catalogue local. Les brawlers sans catégorie restent visibles sous « Toutes les raretés ». Si une recherche GET a déjà limité la collection, effacer la recherche serveur pour retrouver tous les résultats. Le tri, les paramètres de retour de fiche et le formulaire sans JavaScript sont conservés. Le filtre de rareté s’applique à la page chargée et peut être réinitialisé par une navigation.
- **Cartes et modes** — vignettes de 40 × 44 px dans le bilan, catalogue et route WebP existants. La comparaison et le tri utilisent toujours le nom. Le classement des modes dépend du nombre décroissant de parties sur l’archive complète, puis du nom et de la clé. Les classements en Survivant et leurs Top 1 restent distincts des taux de victoire.
- **Clubs et démarrage** — un seul lien « Récap du club » dans la fiche. Le récapitulatif garde son retour au club. Les barres distinguent profils suivis individuellement, membres avec une participation archivée sur la période et membres actuels présents aux deux relevés extrêmes. Une activité non observée ne permet pas de déduire une inactivité réelle. Un club vide conserve ses mouvements et sa courbe éventuelle, sans trois barres vides ni palmarès inutile. Les états vides des fiches sont plus courts. Le bilan Classé sans archive n’empile plus les compteurs à zéro. Un récapitulatif passé sans données propose la semaine en cours.
- **Navigation et images** — Échap ferme la recherche après saisie et le navigateur restitue le focus. Les objectifs signalent la page active. Les grands avatars et les premiers portraits ont priorité sur les images hors écran. Dimensions réservées, initiales de secours et remplacement unique en cas d’erreur. Les icônes en attente restent dans la mise en page pour que le chargement différé fonctionne. Titres et libellés accessibles pour les équipements. Le générateur PNG et sa gestion CORS sont inchangés.
- **Exploitation** — transmission de `BRAWL_UX_V2` à FastAPI dans Compose, valeur par défaut 1. Pas de nouvelle dépendance, appel Supercell, migration SQLite, modification du collecteur, des sauvegardes, des autorisations ou des routes.

## Graphiques et cohérence des données

La recherche du point le plus proche dans les courbes ordonnées utilise une recherche dichotomique. Elle conserve tous les points fournis à la courbe, ses extrema et les ruptures. Le curseur clavier et le tableau restent disponibles. Les variations conservent le vert et le rouge. Trophées, prestige, ELO et clubs gardent leurs couleurs or, bleu clair, violet et bleu. L’anneau est un emblème visuel sans seuil fictif.

- Le tableau de bord utilise les fenêtres glissantes de 7, 30 et 90 jours pour la courbe et de 7 et 30 jours pour le radar. Il conserve le premier relevé de la fenêtre et le dernier par journée parisienne. Les indicateurs du profil utilisent le même calcul à sept jours. La page Trophées propose 7 jours, 30 jours et tout le suivi. Sa variation peut inclure le dernier point complet à la borne ou avant celle-ci. Une indication rend cette différence visible. Pour une même paire de relevés complets, la variation est identique.
- Le calendrier du récapitulatif va du lundi au lundi suivant exclu, heure de Paris. Une semaine en cours est provisoire. Ne pas comparer directement son résultat à une fenêtre de 168 heures. Le taux de victoire conserve le dénominateur des seuls résultats décisifs.
- Pour les clubs, les variations globales peuvent utiliser un point antérieur à la borne. La comparaison des membres utilise le premier et le dernier relevé dans la période. Les trophées de prestige incomplets et les ELO absents ne sont pas convertis en zéros.
- Le tracé Classé respecte la période du profil et ne change pas selon le brawler filtré. Une différence entre deux identifiants de saison consécutifs renseignés interrompt le trait et marque le relevé suivant. Aucun changement de saison n’est déduit d’une baisse de score. Les ruptures de prestige et les points non interprétables restent gérés par le composant commun.

## Performances et régressions observées

Sur 50 000 parties synthétiques, la médiane des modes passe de 1 315,6 à 869,3 ms et celle des cartes de 1 415,9 à 1 285,7 ms. Le pic d’allocations Python des cartes passe de 94 409 à 21 016 Kio. Les lectures avec filtres utilisent toujours les entrées complètes nécessaires. Aucun appel au transport simulé pendant la mesure à chaud.

La première carte compacte mesure 172 px contre 320 px en détaillé à 1280 px. Sur la collection de 111 brawlers, le HTML augmente de 14,6 % et la médiane serveur de 21,2 ms. Le filtre local prend moins de 5 ms au p95 dans le test de mise en page sur ce poste. Les p95 du tableau vide et du club augmentent dans les séries courtes. Ces points devront être surveillés avec des données d’exploitation. [Méthode et résultats détaillés](mesures.md).

## Limites et décisions

- **Blocage local** — aucun défaut fonctionnel restant identifié dans les scénarios exercés. Docker absent de ce poste. Ne pas considérer les contrôles d’infrastructure comme acquis.
- **Avant la mise en ligne** — vérifier la construction et le démarrage réels, la persistance, le passage de la variable en conteneur, le retour arrière, le proxy et les sauvegardes. Contrôler les appareils physiques, Safari, les encoches, le clavier logiciel, le lecteur d’écran et les ressources distantes dans leurs conditions réelles. Les tests de comptes utilisent une messagerie simulée.
- **À surveiller ensuite** — temps de réponse sous charge soutenue, poids HTML de la galerie et du Classé, historiques avec de nombreuses cartes distinctes, latence réelle des images. Toute modification structurelle des requêtes ou du stockage devra faire l’objet d’une décision séparée.

## Synthèse du chantier

| Phase | Résultat |
|---|---|
| [1 · Audit](../README.md) | Identité noire et dorée, composants accessibles, prototype local validé. |
| [2 · Intégration](../phase2/README.md) | Navigation partagée, recherche globale, distinction entre compte et profil public, retour aux gabarits historiques. |
| [3 · Tableau de bord](../phase3/README.md) | Accueil et données réelles, indicateurs, courbes, radar, suivi et gains hebdomadaires. |
| [4 · Pages métier](../phase4/README.md) | Profils, trophées, prestige, Classé, clubs, brawlers, modes, cartes, récapitulatifs et écrans secondaires harmonisés. |
| 5 · Candidat | Galerie plus dense, états vides, vignettes, saisons, performances, contrôles et procédures d’exploitation. |

L’inventaire complet de la phase 5 s’obtient avec `git diff --name-status aa68e8b HEAD`. Pour les cinq phases, utiliser `git diff --stat b12d174 HEAD`.
