# BSTracker · Référencement naturel, phase 2

Travail local sur `feature/rebranding-seo` depuis `4825ac5a4112d6532e202a2cb14016e3ce4e6ff7`. Le commit applicatif `16a3d3c` conserve le logo et les parcours de la phase 1. Le nouveau domaine est livré selon le propriétaire. Aucune vérification ni modification du serveur ou des DNS.

- [Inventaire et matrice des 66 chemins](routes.md)
- [Mesures, tests et limites](validation.md)
- [Coexistence des domaines et Search Console](migration.md)
- [Projet de mentions légales](mentions-legales.md) et [projet de politique de confidentialité et six questions](confidentialite.md#questionnaire-de-validation)
- [Guide sur ordinateur](guide.png) et [recherche de club sur mobile](clubs.png)

## Audit initial

Les pages Jinja rendent déjà le contenu sans JavaScript. Le principal obstacle à la découverte était la formulation des entrées publiques. La recherche d’un joueur occupait le premier écran sans préciser immédiatement le bénéfice du suivi. La page Clubs portait le titre « Clubs — BSTracker » et la page des récaps ne précisait pas le jeu dans le titre. Elles contenaient surtout des formulaires. La navigation exposait trois intertitres avant le titre principal. Les liens personnels supposaient souvent un profil déjà choisi. Les interfaces de données riches dépendaient de tags, filtres, archives ou autorisations.

Trois entrées anonymes sans paramètres étaient admissibles. Les descriptions et Open Graph existaient, avec canonique et image sociale sous condition de domaine connu. Aucun JSON-LD, sitemap ou robots.txt dédié. Les recherches, variations de période, tags et parcours privés étaient déjà exclus par en-tête. Les versions avec comptes ne doivent jamais transmettre leurs libellés, identifiants, favoris ou objectifs aux métadonnées publiques.

Le chargement initial incluait le tri même sans tableau, la logique d’images sur des formulaires sans illustrations, le générateur PNG sans bilan et la feuille complète des pages métier sur les deux formulaires. Les images du héros étaient déjà dimensionnées, avec texte alternatif vide dans un décor masqué aux lecteurs d’écran. Les liens de marque ont un nom accessible. Aucun bénéfice attendu à retarder le premier écran ou remplacer Montserrat.

## Stratégie éditoriale

Les expressions sont des hypothèses d’intention. Aucun volume, gain de trafic ou classement n’est avancé. Une page sert plusieurs formulations proches. L’objectif de lecture précède la recherche par mot-clé.

| Page | Besoin et expressions visées | Action pour le visiteur |
| --- | --- | --- |
| `/` | Brawl Stars tracker, stats et statistiques Brawl Stars, tracker Brawl Stars gratuit, historique des parties | Rechercher un joueur puis activer le suivi du profil principal |
| `/guides/trophees` | Suivi des trophées, prestige, évolution du compte | Comprendre l’écart entre les gains en combat et la variation du profil |
| `/guides/classe` | Statistiques du Classé, suivi ELO | Distinguer rang, relevé de points et résultats dans une saison |
| `/guides/brawlers` | Winrate par brawler | Calculer le dénominateur sur un exemple et comparer des données comparables |
| `/guides/modes-et-cartes` | Statistiques maps et modes Brawl Stars | Isoler une carte et comprendre les résultats de Survivant |
| `/clubs` | Tracker de club Brawl Stars | Chercher un club et distinguer composition, trophées et activité observée |
| `/recaps` | Récapitulatif hebdomadaire Brawl Stars | Choisir le bilan, vérifier sa période et décider quoi partager |
| `/guides/overlay-obs` | Overlay OBS Brawl Stars | Configurer une source privée en cas d’accès autorisé au Studio |

Les outils Clubs et Récaps sont enrichis sur place. Les cinq guides traitent des questions qui exigeaient auparavant la consultation d’une fiche ou d’une interface privée. L’accueil renvoie à chaque entrée. Les guides comportent un fil d’Ariane, des liens contextuels, une action et un accès aux autres outils. Aucun tag d’exemple n’est transformé en lien à explorer. Les guides ne lisent pas les statistiques et ne demandent aucune collecte. L’ouverture du Studio reste contrôlée.

## Contrat technique

[app/seo.py](../../../app/seo.py) regroupe le catalogue des titres, descriptions, libellés et gabarits autorisés. Le routeur enregistre cinq chemins exacts. La liste fixe sert aussi aux liens et au sitemap. Pour ajouter une page, vérifier son utilité indépendante, son statut 200 anonyme, l’absence d’appel Supercell et les tests de maillage avant de l’inscrire. Le XML est construit avec ElementTree. Pas de date fictive, de priorité ou de fréquence. Les dates ne seront ajoutées que si une modification substantielle peut être établie, conformément aux [recommandations sur les sitemaps](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap).

- Sans hôte reconnu, pas de canonique, d’image absolue, de JSON-LD dépendant du domaine ni de sitemap. La description, le titre et les métadonnées textuelles restent disponibles.
- Avec `BRAWL_HOSTNAME=brawliprout.fr` ou `bstracker.fr`, les URL absolues découlent de la configuration de confiance. Jamais de reprise d’une URL, d’un tag ou d’un en-tête visiteur pour construire les canoniques. Les requêtes paramétrées sont exclues même pour des paramètres marketing.
- `BRAWL_SITEMAP_ENABLED` vaut 0 par défaut. Seule la chaîne `1` avec domaine configuré **et hôte demandé** égaux à `bstracker.fr` permet la réponse XML et son annonce dans robots.txt. Sinon, le sitemap renvoie 404 sans cache. Pas de vérification réseau automatique. Les validations opérationnelles préalables sont décrites dans le [plan de migration](migration.md).
- `robots.txt` autorise l’exploration, y compris les ressources de rendu. Aucun chemin privé n’y est énuméré. Un robot doit pouvoir lire la [directive noindex](https://developers.google.com/search/docs/crawling-indexing/block-indexing). Cette directive ne constitue pas un contrôle d’accès.
- Le [gabarit de métadonnées](../../../app/templates/guides/metadata.html) réutilise la même image 1 200 × 630 et fournit les champs Open Graph et Twitter. Sur l’accueil, le graphe relie WebSite et [WebApplication](https://schema.org/WebApplication) gratuite. Ailleurs, le [BreadcrumbList](https://developers.google.com/search/docs/appearance/structured-data/breadcrumb) reprend les deux niveaux visibles. Aucune organisation déclarée sans éditeur confirmé. Aucun avis, note ou partenariat inventé. Un graphe valide ne garantit pas de résultat enrichi.

## Décisions avant la phase 3

Conserver la production actuelle jusqu’à validation de la coexistence OBS, des deux certificats, des comptes et de la messagerie. Maintenir les fiches hors index. Confirmer l’identité et les droits sur le logo, puis finaliser les informations légales hors application. Vérifier la production avec des mesures réelles après autorisation. Les chiffres disponibles ici concernent exclusivement le rendu local. Aucun changement de SQLite, de sauvegardes, de service externe, de quotas, de collecte, de statistiques ou de jetons.
