# Récapitulatifs hebdomadaires V1

## Utilisation

Le tableau de bord, les fiches publiques, le Classé et les clubs ouvrent le bilan du tag sélectionné. Sur `/recaps`, choisir Trophées, Classé ou Club et saisir le tag correspondant. En passant du joueur au club, remplacer le tag par celui du club. La sélection conserve la semaine. Le lien canonique de partage reprend uniquement le tag, le type et le lundi, par exemple `/recaps?tag=2ABC123&type_bilan=classe&semaine=2025-12-29`.

La dernière semaine terminée est sélectionnée par défaut. La semaine courante est provisoire. Les lundis sont calculés dans Europe/Paris avant conversion UTC, du lundi à minuit inclus au suivant exclu. Une semaine peut durer 167, 168 ou 169 heures. Le sélecteur tient compte des semaines du journal du joueur, tous modes confondus, et des relevés associés au type choisi. Une semaine peut donc être vide après filtrage. Le calendrier du club vient de ses compositions enregistrées.

## Interpréter les mesures

- Une absence de données signifie qu’aucun relevé ni combat du périmètre n’est disponible. Zéro combat sur une période observée ne prouve pas l’inactivité. Les journaux de Supercell sont limités et peuvent présenter des lacunes. La série indique la plus longue suite de victoires dans les seules entrées à trophées disponibles. Un résultat inconnu, une égalité ou une défaite l’interrompt.
- Les écarts comparent les premières et dernières valeurs utilisables dans la semaine. Aucune valeur antérieure n’est reportée. La date de chaque extrémité est indiquée. Un seul point ne donne aucun écart. La courbe relie les relevés, sans mesure intermédiaire. Les trophées de compte ne sont enregistrés que lorsqu’ils changent. La progression du prestige utilise les trophées de prestige du compte (série v2), sans déduire un niveau des trophées ordinaires.
- Le filtre `is_trophy_battle` conserve les combats à enjeu identifiables. Le [résultat Survivant](product-analytics-v3/survivant.md) est calculé par format avant regroupement. Les gains nets par brawler additionnent les variations connues des combats attribuables à un seul brawler. Un gain doit être positif. Les duels à choix multiples peuvent contribuer aux volumes de plusieurs brawlers.
- Le rapport Classé V2 agrège les entrées `soloRanked` et `teamRanked` dans la fenêtre. Un coéquipier est identifié par son tag dans la seule équipe du joueur. Les observations compactées de rang et d’ELO tiennent compte de leurs deux horodatages. Si plusieurs saisons identifiées interviennent, le bilan suspend la variation et la courbe. Sans identifiant, une réinitialisation peut passer inaperçue.
- Le taux est égal aux victoires divisées par les victoires et défaites. Les égalités et inconnues restent distinctes. Les palmarès par taux exigent cinq résultats décisifs par défaut, configurables par `BRAWL_RECAP_MIN_GAMES` (minimum 1). Le meilleur coéquipier exige toujours cinq résultats communs décisifs. Les égalités privilégient le volume décisif puis l’ordre stable du rapport, par volume et identité. Le partenaire le plus fréquent et le brawler le plus joué utilisent toutes les participations.
- Le club reprend la dernière composition de la semaine. La couverture dénombre les profils actuellement suivis parmi ses membres et les membres actifs ayant une entrée de tout type. Les participations classées sont individuelles, même dans un match partagé ou joué avant l’arrivée. Le taux collectif additionne les résultats décisifs. Les brawlers éligibles sont classés par victoires, puis volume et nom.
- Les arrivées et les départs confirmés par deux absences consécutives réutilisent les règles Clubs V1 avec deux relevés de contexte antérieurs. La progression des membres communs et le top 3 comparent les compositions aux deux extrémités, avec départage par tag. L’effet de composition soustrait les trophées initiaux des sortants aux trophées finaux des entrants. Les passages intermédiaires et les écarts entre le total officiel et la somme des membres ne sont pas attribués.

## Exploitation et confidentialité

Le routeur synchrone FastAPI utilise le pool de threads. Le bilan lit SQLite à la demande sans écriture, tâche planifiée, appel Supercell ni changement du schéma ou des sauvegardes. Les requêtes temporelles limitent les documents JSON à analyser. La liste des semaines parcourt les horodatages du tag. Une seule requête groupée lit les participations des membres. Le coût augmente avec la longueur du journal et le volume de la semaine. Le processus accepte quatre calculs simultanés et 180 par minute, avec réponse 429 au-delà. Cette protection globale repart à zéro au redémarrage.

La page utilise la navigation habituelle de la session. Le lien et le canevas public utilisent seulement les informations de jeu. Le pseudo vient du cache public ou du journal avec le tag en repli. L’icône du joueur dépend du cache. Les portraits locaux et les images Brawlify à identifiant numérique sont chargés par le navigateur. Les images distantes sont demandées sans référent, en CORS anonyme, avec repli après trois secondes. Aucun proxy. Le même canevas de 1080 × 1080 sert à l’aperçu et au téléchargement PNG. Le partage natif transmet le lien, avec repli sur le presse-papiers puis la sélection manuelle. Le lien reste dynamique. Le PNG fige les chiffres du moment.

## Vérification locale

Depuis PowerShell avec les dépendances de développement installées, les tests utilisent des bases temporaires et des données simulées. Les contrôles de sauvegarde nécessitent age, age-keygen et OpenSSL dans le PATH. Les tests systemd nécessitent Linux.

```powershell
$env:WEEKLY_PREVIEW='1'
.\.venv\Scripts\python.exe -m pytest -q tests/test_weekly.py
Remove-Item Env:WEEKLY_PREVIEW
.\.venv\Scripts\python.exe -m pytest -q -rs
```

La première commande pytest écrit trois pages de démonstration dans .pytest_cache. Pour le contrôle facultatif dans Edge, avec Node et playwright-core disponibles uniquement sur le poste de développement, exécuter `node tests/weekly-browser.cjs`. Le script intercepte les requêtes, simule une panne CDN, télécharge les PNG, contrôle leurs dimensions et teste le partage simulé à 1280, 390 et 320 pixels. Ouvrir les images dans .pytest_cache. Pour une vérification manuelle, ouvrir `/recaps` avec un tag de test déjà archivé sur une instance locale isolée, comparer les extrémités de la courbe et vérifier le lien dans une fenêtre privée.

## Checklist du futur déploiement groupé

- [ ] Après validation des trois sprints et de la CI, identifier la révision commune et l’image précédente. Vérifier le volume persistant, les dernières sauvegardes chiffrées et externalisées et créer une sauvegarde avant mise à jour.
- [ ] Actualiser le validateur depuis cette révision sur le VPS avec `sudo install -o root -g root -m 0644 app/sqlite_backup.py /usr/local/libexec/brawliprout/app/sqlite_backup.py`. Sur le poste de reprise, utiliser le même fichier de la même révision pour les outils de restauration. Garder ce validateur même en cas de retour à l’image précédente.
- [ ] Contrôler Compose, tzdata, la cadence individuelle de 900 secondes, les clubs toutes les 60 minutes et les plafonds existants. Vérifier le seuil des récapitulatifs. Suivre le [guide OVH](deploiement-ovh.md) avec le volume existant.
- [ ] Contrôler le service, le premier cycle, les compteurs API, le Classé, les clubs, les liens publics et les exports sur téléphone. Surveiller les 429 et le temps de lecture.
- [ ] Tester une nouvelle sauvegarde chiffrée externalisée et sa [restauration isolée](plan-reprise-activite.md). Vérifier ranked_profile_points, club_snapshots et club_preferences lorsqu’elles existent, les favoris conservés et les suivis de club désactivés en quarantaine.
