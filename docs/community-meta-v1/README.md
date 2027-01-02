# Community Meta V1

La page `GET /community-meta` décrit les parties à trophées archivées par BSTracker. Elle ne mesure pas la méta mondiale. Le suivi, la fréquence de jeu et les trous du journal influencent les résultats. Un joueur très actif pèse davantage qu’un joueur occasionnel.

## Audit et intégration

Au départ de `dev` (`5d49b90`), la clé primaire de `battles` garantit l’unicité par profil et par clé de partie. Le même combat peut donc apparaître dans plusieurs journaux. Le résultat et la variation de trophées dépendent du profil. Un regroupement par heure seule confondrait aussi des matchs simultanés.

La V1 réutilise la classification des trophées, les règles de résultat et de placement, le catalogue local, le profil principal de session, les filtres Product UX, le tri des tableaux et les cartes du Map Center. Elle ne modifie aucun collecteur. Aucun appel à Supercell, accès aux tables Esport, changement de suivi des clubs ou écriture dans l’archive par le calcul.

- **Accès** — `BRAWL_COMMUNITY_META_ENABLED` vaut 0 par défaut. Sans activation, les liens sont absents et la route répond 404. Pour une recette locale, transmettre `1` au processus de test. La désactivation suffit pour retirer la page. Aucun changement de configuration de déploiement dans cette version.
- **Navigation** — Explorer → Community Meta, ou lien contextualisé depuis une fiche du Map Center pour un mode pris en charge. La page fonctionne aussi sans JavaScript, sauf le tri interactif.
- **Confidentialité** — Le visiteur voit les agrégats. Seule la session permet de comparer le profil principal, sans paramètre de tag. Les réponses sont privées, avec `no-store`. Les compteurs par profil restent en mémoire du serveur. Aucun nom de participant ni liste de contributeurs ne figure dans les statistiques publiques. Le retrait d’un participant exclut le match entier et une modification de la liste de retrait invalide le cache à la consultation suivante.
- **Reprise** — Aucune migration, table, nouvelle base ou donnée à sauvegarder. Les anciennes archives sans `archived_at` ou index temporel restent lisibles. Un redémarrage vide le cache. Après restauration en place, redémarrer pour écarter immédiatement tout ancien agrégat.

## Population et identité d’une partie

1. L’instant de calcul fixe trois fenêtres glissantes inclusives en UTC, 24 heures, 7 jours par défaut et 30 jours. L’interface indique cet instant en heure de Paris. Les dates futures, absentes ou incohérentes avec le JSON sont ignorées.
2. Chaque observation doit satisfaire `is_trophy_battle`. Le Classé compétitif, les amicaux, les Duels multisélections, le Survivant sans format identifié et les modes non reconnus sont hors périmètre. Solo, duo et trio restent séparés. Une carte nommée est nécessaire. Sa clé est l’ID si disponible, sinon le nom sans distinction de casse. Les données avec et sans ID restent séparées pour éviter une jointure incertaine.
3. Il faut 2 à 12 participants aux tags distincts exploitables et un seul brawler identifiable pour le propriétaire du journal. Un ancien nom rejoint son ID si le catalogue local le résout sans ambiguïté. Le MVP ne fournit jamais une seconde sélection. Les adversaires et coéquipiers sans journal propre ne fournissent aucune observation.
4. À horodatage UTC identique, la liste triée des tags normalisés identifie le match, indépendamment de l’ordre des équipes. Des listes disjointes restent des parties séparées. Des listes différentes qui se chevauchent, deux observations de la même source, ou un désaccord sur la carte ou le mode rendent le groupe ambigu et l’excluent. Cette règle est une approximation en l’absence d’identifiant universel. Elle suppose les mêmes horodatages et participants et ne reconstitue pas les journaux manquants.

## Calculs et seuils

| Mesure | Population et calcul |
| --- | --- |
| Parties | Nombre de matchs distincts ayant au moins une sélection exploitable dans le contexte. Dans une ligne, seuls les matchs où le brawler a été sélectionné comptent. Les volumes des lignes ne s’additionnent pas. |
| Sélections | Une par couple partie et propriétaire du journal. Si deux profils jouent le même brawler dans un combat, celui-ci fournit deux sélections et une partie. |
| Taux de sélection | 100 × sélections du brawler / sélections de tous les brawlers du même contexte période, mode et carte. Le filtre brawler masque les autres lignes en gardant cette référence. |
| Taux de victoire | 100 × victoires / (victoires + défaites) pour les sélections concernées. Égalités et résultats inconnus restent dans les volumes. Sans décision, le taux et l’écart sont indisponibles. |
| Survivant | Règles existantes de `battle_outcome` et `showdown_rank`. Les places 5 en solo, 3 en duo et 3 en trio correspondent à une égalité. Les places meilleures gagnent, les moins bonnes perdent. Un rang invalide reste inconnu. |
| Écart | Taux du profil principal moins taux communautaire en points, avant arrondi, sur les mêmes filtres. La communauté inclut ce profil. |

**Seuil communautaire** — Au moins 30 parties distinctes avec une décision pour ce brawler et au moins 5 profils distincts ayant une décision. Les brawlers en dessous du seuil restent descriptifs, signalés comme insuffisants et rangés après les autres par volume. Le tri manuel ne modifie jamais les conseils.

**Classement** — Pour les brawlers éligibles, tri décroissant par borne basse de Wilson à 95 %, puis volume décroissant et nom. Avec `p = V / n`, `n = V + D`, `z = 1,96` et `c = z² / n`, la borne vaut `(p + c/2 − z × √((p(1−p) + c/4)/n)) / (1 + c)`. Cette pénalisation réduit l’effet des taux extrêmes à petit volume. L’écran affiche le taux brut et ses effectifs.

**Conseils** — Au plus trois brawlers remplissant le seuil communautaire, avec au moins 10 décisions personnelles et deux taux strictement supérieurs à 50 %. L’ordre suit la somme des deux bornes de Wilson à poids égaux. Les seuils sont des choix de produit pour cette V1. Ils limitent les conseils fondés sur quelques matchs ou un seul profil tout en laissant une comparaison possible sur un historique personnel plus court. Les observations partagées et répétées sont corrélées. Le score sert au tri et ne garantit ni indépendance, ni avantage statistiquement démontré. Aucun ajustement par trophées, composition, niveau, version du jeu ou disponibilité du brawler dans le profil.

**Rotations** — À chaque rendu, lecture seule de l’instantané JSON du Map Center. Les cartes doivent être actives à cet instant et l’instantané doit être sans erreur et dater de moins de 15 minutes. Chaque carte recalcule le premier conseil sur le couple mode et carte en conservant période et brawler. À défaut, elle peut montrer le premier brawler communautaire éligible au-dessus de 50 %, avec son seul taux BSTracker. Les cartes non confirmées disparaissent sans bloquer les statistiques. L’historique des rotations peut rester désactivé. Les horaires de fin sont en UTC. Une page déjà ouverte nécessite un rechargement pour refléter les changements.

## Coût et limites opérationnelles

L’index existant `battles_played_at` borne le parcours aux 30 derniers jours. La pagination par date et rowid, sans OFFSET, libère le curseur avant le décodage de chaque lot de 512 lignes. Le rowid maximal de départ borne les insertions concurrentes ordinaires. Les lots ne forment pas une transaction de lecture unique. Une suppression concurrente peut se refléter partiellement jusqu’au prochain calcul. Pour une ancienne base sans index, un parcours ordonné unique évite de répéter un tri par lot mais garde le curseur ouvert plus longtemps.

Un verrou sérialise la reconstruction à la demande par processus. Les requêtes simultanées attendent le premier calcul. Le cache est réutilisable 10 minutes, puis remplacé à la demande. Les nouvelles parties peuvent donc attendre ce délai. Les trois tranches de temps disjointes partagent une seule lecture. La mémoire dépend des combinaisons observées de tranche, mode, carte, brawler et profil, sans conservation des JSON. Plusieurs workers multiplient cette charge. Avant activation sur un très grand historique, mesurer la mémoire et la latence à froid sur un volume représentatif.

Mesure locale Windows, Python 3.14.7, sur 50 000 parties synthétiques, 50 profils, 4 cartes et 12 brawlers. Le plan SQLite utilise `SEARCH battles USING INDEX battles_played_at`, sans tri temporaire. Résultats d’une exécution de la recette finale, hors préparation des données.

| Opération | Durée |
| --- | ---: |
| Reconstruction à froid | 1,521 s |
| Rapport sur cache chaud, médiane de 100 calculs | 0,459 ms |
| Page authentifiée via TestClient, médiane de 20 requêtes | 13,52 ms |

Ces chiffres ne prédisent pas la latence du VPS. Les JSON synthétiques sont courts et le test de volume utilise une seule perspective par partie. Les cas de déduplication et de concurrence sont testés séparément.

## Reproduire la recette

Depuis la racine, avec les dépendances de développement et Playwright pour Node disponible pour la vérification visuelle. Les tests emploient des archives temporaires et un transport HTTP simulé. Le script navigateur intercepte toutes les requêtes et ne sert que les fichiers locaux.

```powershell
python -m pytest -q tests/test_community_meta.py
$env:PYTHONPATH = "tests"
$env:META_OUT = ".pytest_cache/meta"
python -m pytest -p conftest docs/community-meta-v1/qualification.py -s -q
$env:META_BROWSER = "msedge"
node docs/community-meta-v1/browser.cjs
```

Edge a contrôlé les vues profil, visiteur et sélection vide à 320, 390, 768, 1024, 1280 et 1920 px, ainsi que le tri ascendant et descendant. Le bandeau des rotations défile horizontalement dans son propre cadre.

[Conseils sur ordinateur](stats-1280.png) · [Filtres sur mobile](stats-390.png) · [Tableau sur ordinateur](table-1280.png) · [Comparaison sur mobile](table-390.png)
