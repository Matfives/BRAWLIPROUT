# Matrice d’indexation et audit des routes

Comparaison du catalogue FastAPI en mémoire entre `4825ac5` et la phase 2. Les 59 chemins initiaux conservent leurs méthodes. Cinq guides et deux fichiers techniques portent le total à 66, hors montage StaticFiles. OpenAPI reste désactivé sur le réseau. Les identifiants d’opération dupliqués signalés lors de l’inspection de routes multiméthodes préexistantes n’affectent pas le routage.

**Oui** désigne exclusivement le GET anonyme sans paramètres avec réponse 200. Une session, une recherche, une variante avec paramètres, un POST, une redirection ou une erreur sort de cette liste. Le serveur envoie alors `X-Robots-Tag: noindex, nofollow`. Le gabarit commun ajoute la balise correspondante et omet les métadonnées publiques. Les réponses techniques sans gabarit, dont OBS, s’appuient sur l’en-tête. Les fichiers d’exploration valides portent uniquement `noindex`. Les fichiers statiques de rendu sans paramètres restent explorables et hors sitemap.

| Chemin | Méthodes | Indexation | Justification |
| --- | --- | --- | --- |
| `/` | GET | Oui | Outil ou guide autonome sans identifiant |
| `/admin` | GET | Non | Administration et contrôles réservés |
| `/admin/streaming` | GET, POST | Non | Administration et contrôles réservés |
| `/admin/streaming/pilotage` | GET, POST | Non | Administration et contrôles réservés |
| `/admin/streaming/sessions` | GET | Non | Administration et contrôles réservés |
| `/admin/utilisateurs` | GET, POST | Non | Administration et contrôles réservés |
| `/admin/{section}` | GET | Non | Administration et contrôles réservés |
| `/brawlers` | GET | Non | Contexte personnel ou action privée |
| `/brawlers/{brawler_id}` | GET | Non | Contexte personnel ou action privée |
| `/cartes` | GET | Non | Contexte personnel ou action privée |
| `/cartes/apercu/{image_id}.webp` | GET | Non | Illustration technique |
| `/clubs` | GET | Oui | Outil ou guide autonome sans identifiant |
| `/clubs/{code}` | GET, POST | Non | Recherche, tag personnel, fiche dynamique ou action |
| `/connexion` | GET, POST | Non | Authentification ou gestion du compte |
| `/deconnexion` | POST | Non | Authentification ou gestion du compte |
| `/guides/brawlers` | GET | Oui | Outil ou guide autonome sans identifiant |
| `/guides/classe` | GET | Oui | Outil ou guide autonome sans identifiant |
| `/guides/modes-et-cartes` | GET | Oui | Outil ou guide autonome sans identifiant |
| `/guides/overlay-obs` | GET | Oui | Outil ou guide autonome sans identifiant |
| `/guides/trophees` | GET | Oui | Outil ou guide autonome sans identifiant |
| `/inscription` | GET, POST | Non | Authentification ou gestion du compte |
| `/joueurs` | GET | Non | Recherche, tag personnel, fiche dynamique ou action |
| `/joueurs/{tag}` | GET | Non | Recherche, tag personnel, fiche dynamique ou action |
| `/joueurs/{tag}/brawlers` | GET | Non | Recherche, tag personnel, fiche dynamique ou action |
| `/joueurs/{tag}/brawlers/{brawler_id}` | GET | Non | Recherche, tag personnel, fiche dynamique ou action |
| `/joueurs/{tag}/cartes` | GET | Non | Recherche, tag personnel, fiche dynamique ou action |
| `/joueurs/{tag}/favori` | POST | Non | Recherche, tag personnel, fiche dynamique ou action |
| `/joueurs/{tag}/modes` | GET | Non | Recherche, tag personnel, fiche dynamique ou action |
| `/joueurs/{tag}/modes/{mode}` | GET | Non | Recherche, tag personnel, fiche dynamique ou action |
| `/joueurs/{tag}/modes/{mode}/carte` | GET | Non | Recherche, tag personnel, fiche dynamique ou action |
| `/joueurs/{tag}/profil-principal` | POST | Non | Recherche, tag personnel, fiche dynamique ou action |
| `/joueurs/{tag}/ranked` | GET | Non | Recherche, tag personnel, fiche dynamique ou action |
| `/joueurs/{tag}/trophees` | GET | Non | Recherche, tag personnel, fiche dynamique ou action |
| `/local/brawlers` | GET | Non | Configuration locale |
| `/local/brawlers/{brawler_id}` | GET | Non | Configuration locale |
| `/local/cartes` | GET | Non | Configuration locale |
| `/local/modes` | GET | Non | Configuration locale |
| `/local/modes/{mode}` | GET | Non | Configuration locale |
| `/local/modes/{mode}/carte` | GET | Non | Configuration locale |
| `/local/objectifs` | GET | Non | Configuration locale |
| `/local/objectifs/{brawler_id}` | POST | Non | Configuration locale |
| `/local/ranked` | GET | Non | Configuration locale |
| `/local/skins` | GET | Non | Configuration locale |
| `/local/skins/{skin_id}/collection` | POST | Non | Configuration locale |
| `/local/tableau-de-bord` | GET | Non | Configuration locale |
| `/local/trophees` | GET | Non | Configuration locale |
| `/modes` | GET | Non | Contexte personnel ou action privée |
| `/modes/{mode}` | GET | Non | Contexte personnel ou action privée |
| `/modes/{mode}/carte` | GET | Non | Contexte personnel ou action privée |
| `/mot-de-passe-oublie` | GET, POST | Non | Authentification ou gestion du compte |
| `/objectifs` | GET | Non | Contexte personnel ou action privée |
| `/objectifs/{brawler_id}` | POST | Non | Contexte personnel ou action privée |
| `/overlay` | GET | Non | Source privée ou lecture Bearer |
| `/overlay/state` | GET | Non | Source privée ou lecture Bearer |
| `/parametres` | GET, POST | Non | Authentification ou gestion du compte |
| `/ranked` | GET | Non | Contexte personnel ou action privée |
| `/recaps` | GET | Oui | Outil ou guide autonome sans identifiant |
| `/robots.txt` | GET | Non | Fichier de découverte |
| `/sitemap.xml` | GET | Non | Fichier de découverte |
| `/skins` | GET | Non | Catalogue filtrable et contexte de collection |
| `/skins/illustration/{skin_id}.webp` | GET | Non | Illustration technique |
| `/skins/{skin_id}/collection` | POST | Non | Contexte personnel ou action privée |
| `/streaming` | GET, POST | Non | Disponibilité et données propres au compte |
| `/streaming/sessions` | GET | Non | Disponibilité et données propres au compte |
| `/tableau-de-bord` | GET | Non | Contexte personnel ou action privée |
| `/trophees` | GET | Non | Contexte personnel ou action privée |

## Profils et clubs

Aucune fiche individuelle n’est retenue. La recherche d’un profil peut exécuter `collect_recent` et le chargement d’un club non suivi peut appeler `service.fetch`. Les exposer en masse créerait du trafic Supercell. Un tag associe potentiellement un pseudo, des coéquipiers, un club, des horaires et une trajectoire de jeu à une personne mineure. Une consultation publique ne démontre ni l’âge ni l’accord ni la propriété du compte de jeu. Aucun tag n’est dérivé des favoris, du profil principal, des sessions ou des archives pour alimenter le maillage.

Avant toute exception, valider la finalité, la base juridique, les droits et la protection des mineurs et des autres participants. Exiger une sélection explicite, une procédure de retrait rapide, un examen humain du contenu, une URL stable en 200, suffisamment d’historique distinct et une lecture locale sans rafraîchissement. Exclure les données de compte et les identifiants de tiers. Repasser en noindex et retirer du sitemap en cas d’erreur, de retrait, de page pauvre ou d’archive obsolète. La sélection, le seuil de qualité et le mécanisme de preuve restent à décider.
