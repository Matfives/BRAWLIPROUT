# Brawliprout · Phase 2 — Intégration du Design System et navigation

Point de départ `feature/ux-visual-v2` à `fb65622`. Le [prototype validé](../index.html) reste indépendant. La V2 est activée par défaut. Aucune modification du schéma, des données de production, du collecteur, des sauvegardes, des autorisations ou des routes. Aucune dépendance ajoutée.

### Comparatif

| Fenêtre | Ancien gabarit | Navigation et pilote V2 |
|---|---|---|
| Ordinateur 1280 × 980 | [Avant](before1280.png) | [Après](dashboard1280.png) |
| Mobile 390 × 844 | [Avant](before390.png) | [Après](dashboard390.png) · [Menu d’un joueur consulté](menu390.png) |

Les captures proviennent du rendu FastAPI et Jinja avec le même compte de test et un transport HTTP simulé. Les valeurs sont celles des fixtures. Aucune donnée personnelle de production ni valeur du prototype n’alimente le pilote. Un tiret correspond à une mesure absente. La comparaison utilise les deux valeurs du commutateur de rendu.

## Ce qui change

- **Présentation.** Les variables `--ux-*`, la signature B!, le fond graphite, les panneaux, les icônes SVG, les couleurs des indicateurs, les chiffres tabulaires et les rayons reprennent la phase 1. La feuille dédiée est chargée après les styles historiques, uniquement en V2. Les nouveaux sélecteurs ciblent les composants préfixés ou le tableau de bord pilote. Aucun import de la démo.
- **Ordinateur.** Un seul composant compose les destinations de Mon espace et Explorer. Le rail fixe défile indépendamment, y compris sur une fenêtre basse. Il conserve les raccourcis vers favoris et objectifs quand ils sont disponibles. Le menu du compte reste celui de l’application avec paramètres, administration sous condition et formulaire de déconnexion protégé.
- **Tablette et mobile.** Jusqu’à 1090 px inclus, la barre basse donne quatre ou cinq accès selon le contexte. Le dialogue Menu reprend la liste calculée par Jinja. Les marges de défilement et l’espace en fin de page intègrent la barre de 66 px et les zones sûres. Le rail redevient disponible sur petit écran avec la requête CSS de détection de scripts désactivés dans les navigateurs compatibles.
- **Accessibilité.** Lien d’évitement conservé, intitulés de navigation, état courant, focus visible, dialogues natifs, fermeture par Échap et bouton, messages de saisie avec rôle de statut. Transitions courtes uniquement en l’absence de préférence de réduction des mouvements.
- **Pilote.** Quatre indicateurs issus du contexte existant — trophées, niveau de prestige, brawlers et hypercharges. Le total archivé est identifié, une mesure partielle porte la borne ≥ et les absences restent distinctes du zéro. Le lien historique est maintenu. L’identité, le club et les raccourcis suivent les indicateurs. Les états du suivi, l’actualisation, les gains, la collection et les parties restent accessibles. Les graphiques avancés et les compteurs animés relèvent de la phase 3.

### Contexte et recherche

| Situation | Comportement |
|---|---|
| Visiteur | Recherche publique, connexion, clubs et récaps. Les statistiques par joueur nécessitent une sélection. |
| Compte sans profil | Accès au tableau de bord d’activation et à la recherche. Choix explicite du profil et du suivi via les formulaires existants. |
| Compte avec profil | Tableau de bord personnel, ancre Mon profil, statistiques du compte, objectifs, favoris et club connu. L’espace local garde ses chemins dédiés. |
| Autre joueur | Tag affiché et chemins publics pour les trophées, le Classé, les brawlers, les modes et le récap. Retour au compte distinct. Retour à la grille avec ses paramètres depuis une fiche de brawler. |
| Club | Contexte club séparé du tag joueur. Lien vers le bilan du club et navigation des membres vers les profils. Mon club utilise le profil rendu ou le dernier profil en mémoire. Si le club est inconnu, ce lien ouvre la recherche de clubs. |

La loupe, Ctrl K et Cmd K ouvrent le même dialogue. Joueur et club utilisent leur tag. Un brawler se cherche par nom dans la collection du joueur courant, avec saisie d’un tag si aucun joueur n’est sélectionné. Les destinations sont les formulaires GET existants et leur paramètre de recherche. Aucun appel à la frappe. Les erreurs de saisie sont annoncées dans la fenêtre. Le serveur conserve la gestion des tags introuvables, des indisponibilités et des listes sans résultat. La consultation ne remplace jamais le profil principal et ne déclenche aucun suivi.

### Retour arrière

Définir `BRAWL_UX_V2=0` dans l’environnement du processus FastAPI puis le redémarrer. La variable est lue à l’import. Retirer cette valeur ou mettre `1` puis redémarrer pour rétablir la V2. En conteneur, transmettre la variable au processus. Le commutateur conserve les anciens blocs de navigation et de présentation du profil. Les données restent identiques. Aucun redémarrage de production effectué.

## Contrôles

- **Tests ciblés.** 158 réussites dans les modules UX, accueil, compte, tableau de bord, profils publics, classements, brawlers, clubs, récapitulatifs et historiques de trophées et prestige.
- **Suite complète.** Sur la version stabilisée, `python -m pytest -q -rs` a donné 664 réussites et 19 tests ignorés en 186 s. Relance des deux modules `test_offsite_backup.py` et `test_offsite_recovery.py` avec OpenSSL de Git ajouté au PATH du processus — 38 réussites, 4 tests ignorés. Au total, 679 tests distincts réussis sur 683, aucun échec. Deux tests de liens symboliques indisponibles et deux tests Linux/systemd restent ignorés sur ce poste Windows. Avertissement de dépréciation Starlette relatif à httpx. Une exécution intermédiaire avait chargé des gabarits modifiés après le démarrage du processus Python. La suite finale a été relancée dans un processus neuf.
- **Parcours.** Le test `tests/test_ux_navigation.py` vérifie le retour à l’ancien rendu, les liens publics depuis le Classé, les modes et le bilan, l’absence d’appel pour la navigation sur archive, le compte sans profil, puis le passage au club et à un membre sans changer le joueur personnel.
- **Edge sans interface.** Largeurs 320, 390, 768, 1280 et 1920 px. Pages HTML issues de TestClient, fichiers statiques locaux et requêtes externes bloquées. Contrôle du tableau de bord avant/après, accueil visiteur, compte sans joueur, profil public, club, Classé public, récap, brawlers et modes. Vérification complémentaire de huit écrans — connexion, inscription, paramètres, trophées, cartes, objectifs, Classé personnel et skins. Aucun débordement horizontal du document observé.
- **Interactions.** Test de la barre mobile et de la visibilité du pied de page une fois le défilement terminé. Défilement autonome du rail sur écran de 520 px de haut. Vérification des raccourcis clavier, de la restitution du focus, du menu du compte, des transitions réduites, d’un tag invalide et des destinations soumises pour les trois types de recherche. Aucune requête pendant la saisie testée.
- **Coût local.** Après deux passages de chauffe par présentation, 20 requêtes TestClient par version dans un ordre alterné sur le même compte en cache. Temps médian de réponse de 33,82 ms avant et 34,98 ms après. Aucun nouvel appel au transport simulé. Taille HTML de 14 488 à 19 951 octets, soit de 3 625 à 4 952 octets en estimation gzip. CSS et JS supplémentaires de 8 637 et 3 031 octets, environ 3,6 ko ensemble en gzip. La compression effective dépend du serveur.

### Limites

Les mesures sont locales. Elles ne prédisent ni la latence du VPS ni le rendu sur tous les téléphones. Le toucher a été émulé sous Edge. Les encoches physiques, le clavier virtuel, Safari, Android réel et les lecteurs d’écran restent à valider sur appareil. Les pages métier hors pilote conservent leurs composants internes historiques. La recherche ne fournit pas de suggestions réseau. Les contrôles n’ont pas nécessité d’accès à la production.

### Fichiers

| Chemin | Rôle |
|---|---|
| `app/main.py`, `app/game_images.py` | Commutateur Jinja et lecture du tag du club en mémoire |
| `app/templates/base.html`, `app/templates/ux/navigation.html`, `app/templates/ux/components.html` | Enveloppe, destinations, recherche et macros |
| `app/templates/dashboard.html`, `app/templates/profile_card.html`, `app/templates/home.html` | Pilote, identité et ancre des favoris |
| `app/static/ux-v2.css`, `app/static/ux-v2.js` | Styles isolés, menus et recherche |
| `tests/test_ux_navigation.py` | Non-régression des contextes et du retour arrière |
| `docs/ux-v2/phase2/` | Rapport et cinq captures |
