# Esport V1.4 · Coach Center visuel

La branche `feature/esport-v1-visual-coach` part de `origin/dev` au commit `274d2d3`. La recette humaine reste à valider avant toute mise en production.

## Ce qui change

Pour un gestionnaire, **Esport** ouvre directement la dernière équipe disponible. Le sélecteur affiche organisation et roster. **Paramètres** donne accès aux membres, rosters, organisations, invitations et à l’annuaire. Sans équipe, on retrouve la création et les invitations. Les visiteurs conservent l’annuaire public.

Le bilan montre un exercice concret, les joueurs concernés, les portraits des brawlers et les résultats. Ouvrir **Pourquoi ?** puis **Voir les chiffres** pour examiner les preuves. Les quatre autres onglets donnent accès aux joueurs, aux compositions, aux cartes et modes et à l’historique. Les libellés courts sur mobile sont Bilan, Joueurs, Compos, Cartes et Matchs.

| Écran | Téléphone | Ordinateur |
|---|---|---|
| Avant · V1.3 | [390 px](../esport-v1.3/mobile.png) | [Ordinateur](../esport-v1.3/desktop.png) |
| Bilan | [390 px](global-390.png) | [1 366 px](global-1366.png) |
| Joueurs | [390 px](joueurs-390.png) · [Fiche ouverte](fiche-390.png) | [1 366 px](joueurs-1366.png) |
| Compositions | [390 px](compos-390.png) | [1 366 px](compos-1366.png) |
| Cartes et modes | [390 px](cartes-390.png) · [Aperçus](apercus-390.png) | [1 366 px](cartes-1366.png) |
| Historique | [390 px](historique-390.png) | [1 366 px](historique-1366.png) |

Les captures avant et après emploient deux jeux fictifs différents. L’ancien écran unique n’avait pas d’équivalent séparé pour chaque onglet.

![Compositions observées sur trois classements](compos-1366.png)

## Recette privée

Depuis un checkout de cette branche sans .env avec les dépendances de développement installées, exécuter `python -m scripts.preview_esport`. Ouvrir [la connexion locale](http://127.0.0.1:18774/connexion). Le script crée une base temporaire, désactive la bêta et démarre Uvicorn sur la boucle locale sans les tâches de démarrage. Il bloque également les connexions réseau sortantes du processus hors boucle locale. Il n’entre pas dans l’image de production. Utiliser uniquement sur un poste privé, sans tunnel ou exposition réseau. Ctrl+C arrête le serveur. Relancer le script recrée la base.

| Pseudo | Mot de passe fictif | Parcours attendu |
|---|---|---|
| Nova | Soleil-Recette-42 | Propriétaire de l’organisation Éclipse |
| CoachMax | Soleil-Recette-42 | Gestion par invitation acceptée |
| AdminSite | Soleil-Recette-42 | Administration globale puis supervision en lecture seule |
| Visiteur | Soleil-Recette-42 | Aucune organisation, aucun accès privé |

1. Se connecter avec Nova. Sur téléphone, choisir Menu puis Esport. Vérifier l’ouverture directe d’Alpha. Les 400 parties de cette équipe se répartissent en 363 Trophées et 37 Classé. En Trophées sur 30 jours, on attend 179 victoires, 165 défaites, 10 égalités et 9 résultats inconnus.
2. Repérer l’exercice du trio El Costo, Mortis et Corbac. Ouvrir la justification puis les 44 parties du groupe. Vérifier 4 victoires et 38 défaites. Comparer les cartes, puis effacer les filtres.
3. Dans Joueurs, ouvrir la fiche d’Ax7. Comparer son journal et ses résultats d’équipe. Chaque membre d’Alpha a 12 observations supplémentaires sans ses coéquipiers. Examiner ses brawlers, les résultats par mode et les duos.
4. Dans Compos, comparer les trois classements. Changer de regroupement pour voir les échanges de brawlers. Contrôler que les petites séries restent accessibles dans toutes les compos. Ouvrir la première composition du classement des meilleures, puis ses 45 parties. Changer de page. Filtrer par joueur, carte et mode.
5. Sélectionner Espoirs, revenir à l’accueil puis ouvrir Esport. Vérifier la réouverture de ce roster de 30 parties. Retrouver les paramètres et l’annuaire. Tester les invitations depuis un second profil de navigateur.
6. Avec Visiteur, une adresse privée copiée depuis Nova doit être refusée. Avec AdminSite, ouvrir /admin/esport, Éclipse puis Coach Center. Vérifier le bandeau de supervision, l’absence de gestion et la journalisation. Un administrateur global sans délégation ne peut pas emprunter la route privée ordinaire.
7. Sur un téléphone réel, demander à un novice de retrouver la prochaine action et d’expliquer en ses mots les chiffres qui la justifient. Recueillir les points de blocage. Cette validation avec le public visé reste ouverte.

## Audit graphique et réutilisation

| Usage existant | Ressource commune reprise dans le Coach Center |
|---|---|
| Pages Brawlers, fiches, comparaisons et historique | Macro `portrait` de `app/templates/brawler_portrait.html`, catalogue local `app/data/brawler_catalog.json` et ses caches, `brawler_display_name`, `brawler_portrait_path`. Les 111 WebP de `app/static/brawler-portraits/` restent indexés par ID Supercell. |
| Modes Trophées et Classé | `MODE_ICONS` et fichiers de `app/static/mode-icons/`, avec le visuel showdown partagé pour les variantes. |
| Aperçus de cartes | `find_map_preview`, index et ZIP locaux, macro `map_image` et route existante `/cartes/apercu/{image_id}.webp` avec son cache HTTP. |
| Clubs, Classé et roster | `cached_icon`, `rank_info` et `game_icon`. Les images de profils et emblèmes disponibles passent par le CDN déjà utilisé par le site. Une initiale et le nom du rang restent lisibles si le CDN est inaccessible. |
| Navigation et images manquantes | Pictogrammes de `ux/components.html`, emplacements réservés et `game-images.js` existants. |

Aucun téléchargement de ressources pour le dépôt, aucune copie de portrait, aucun catalogue parallèle, aucune nouvelle dépendance. Les captures ont été réalisées en bloquant le trafic extérieur au navigateur pour tester les remplacements des profils et rangs. Les portraits de brawlers et aperçus locaux restent disponibles hors ligne.

## Périmètres et classements

`esport_matches.attribute` continue de rapprocher les perspectives à l’instant de la partie. Les conflits, retraits et appartenances restent traités avant agrégation. Le résultat personnel décrit les observations datées et valides du journal propre du joueur pendant son appartenance, y compris les parties où il est seul représentant. Il exclut les ambiguïtés et reste limité au type et à la période, indépendamment des filtres collectifs. Les résultats d’équipe avec un joueur ne mesurent pas son impact causal. Les rôles affichés sont actuels. Aucune reconstruction des rôles anciens.

`esport_visual.dashboard` regroupe les matchs attribués, une seule fois par rencontre. Une composition exige une équipe de trois et trois membres autorisés du même côté. Les groupes de trois dans un 5 contre 5 restent visibles dans les statistiques d’expérience commune, sans être considérés comme une composition complète.

- **Joueur + brawler** regroupe les trois couples triés par joueur. Une permutation change le groupe.
- **Brawlers** trie les trois ID et conserve les répétitions. Une permutation entre joueurs ne change rien.
- **Joueurs** regroupe le trio indépendamment des choix. Un choix absent laisse le trio identifiable mais interdit le classement par brawlers et par couples.
- **Fréquence** = nombre de matchs du groupe divisé par les parties complètes du regroupement après filtres de joueur, mode, carte, période et catégorie. La consultation d’une composition cible son historique et ses cartes. Les classements restent calculés sur l’ensemble de comparaison.
- **Plus jouées** exige 10 parties, tous résultats compris. Pour les deux autres tops il faut 10 décisions au minimum. Les égalités et inconnus ne participent pas au taux. Les meilleures sont triées par borne basse décroissante de [Wilson à 95 %](../esport-v1.3/README.md), uniquement au-dessus de 50 %. Les moins performantes sont triées par borne haute croissante, uniquement en dessous de 50 %. Le volume puis la clé départagent les égalités. Les intervalles chevauchant 50 % ne sont pas classés dans ces deux tops. Aucun remplissage artificiel. Le même principe limite les palmarès personnels à trois brawlers.
- **Confiance** exploratoire sous 30 décisions ou avec avertissement de couverture. Les conseils exacts passent à modérés dès 30, bons dès 100 si la fourchette exclut la parité et que le suivi ne présente pas d’alerte. Les groupes dépendent des adversaires et des cartes. Aucun pronostic, classement de joueurs, conseil de draft ou jugement sur la méta.
- **Courbe** de deux à huit groupes chronologiques de tailles voisines, au moins dix parties par groupe. Un point sans décision est absent. Le calcul de variation entre les deux moitiés reste celui de V1.3.

## Accès, charge et limites

Un cookie HttpOnly protégé comme les cookies du site mémorise une empreinte liée à la session pendant 30 jours maximum. Un changement de session invalide le choix. Le serveur recherche de nouveau les rosters actifs gérables à chaque entrée et vérifie aussi la lecture individuelle. Le sélecteur est borné aux 500 premiers rosters. Le premier choix est alphabétique. Les filtres de joueur et de composition utilisent des identifiants opaques de session. Les vérifications serveur restent obligatoires.

La supervision utilise `require_admin`, vérifie à nouveau les droits globaux dans la transaction d’audit puis dans l’instantané, et écrit `admin_coach` avec acteur, organisation, roster et horodatage. L’audit porte sur chaque chargement serveur. Les changements d’onglet dans un rapport déjà reçu ne déclenchent pas une nouvelle requête. Pas de stockage des matchs dans le navigateur, d’export ou de cache partagé. Une page déjà affichée ne peut pas être effacée à distance après une révocation.

Les onglets partagent un rapport rendu côté serveur. Les filtres et pages relisent un instantané autorisé. Les limites de 6 000 observations, 12 Mio, 32 Kio par entrée, deux calculs simultanés et les protections temporelles de SQLite sont conservées. Les listes sont paginées par 12. La fiche résume les 12 choix les plus fréquents, avec accès au tableau paginé de l’équipe. Les profils et rangs dépendent des données déjà en mémoire. Aucun nouveau schéma, aucun appel Supercell supplémentaire, aucune activation du suivi Esport. Le bot Discord reste inchangé.

## Mesures et contrôles

Exécution locale de `python -m scripts.bench_esport` après la suite Windows. La mesure inclut les projections visuelles et exclut le rendu HTML. Trois journaux fictifs par match, cinq lectures seules puis trois paires de requêtes simultanées par taille. Les compositions répétées de ce banc sont plus simples que des historiques réels.

| Observations | Matchs analysés | Médiane seule | Médiane à deux | Max à deux |
|---:|---:|---:|---:|---:|
| 90 | 30 | 5,6 ms | 7,6 ms | 13,4 ms |
| 1 500 | 500 | 62,1 ms | 97,8 ms | 144,5 ms |
| 6 000 | 2 000 | 272,2 ms | 552,1 ms | 588,1 ms |
| 30 000 | 2 000, lecture partielle | 269,7 ms | 427,5 ms | 564,2 ms |

- Windows Python 3.14 · 917 réussites, 11 ignorés, 1 avertissement de dépréciation TestClient, 249,64 s. Les exclusions couvrent les mesures Discord facultatives, un environnement bot distinct, Caddy, les liens symboliques et systemd. La suite Esport a été rejouée après les derniers ajustements, 67 réussites en 30,61 s dont 10 nouveaux cas.
- JavaScript · 6 tests réussis. Bot Discord hors ligne · 69 tests réussis en 8,389 s.
- Edge sans interface · quatre connexions par le formulaire réel, accès direct depuis le menu sur ordinateur et mobile, ouverture de fiche, filtre de composition puis de mode, sélection et réouverture d’Espoirs. Cinq sections à 320, 375, 390 et 1 366 px, aucun débordement horizontal constaté sur les 20 vues principales.
- Les contrôles Linux et Docker sont rattachés au commit de la PR. Aucune mesure sur le VPS, aucun déploiement. La recette humaine sur téléphone et l’observation des ressources en charge réelle restent nécessaires.
