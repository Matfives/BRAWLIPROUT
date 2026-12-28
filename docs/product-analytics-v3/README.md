# BSTracker · Sessions de jeu

[Galerie HTML locale](galerie.html) · [Qualification finale](qualification.md) · [Intégration et repli](livraison.md)

Les mesures et tests ci-dessous décrivent la première livraison locale. La qualification finale couvre aussi les protections de concurrence et le changement de profil pendant un export.

Travail local sur `feature/product-analytics-v3`, depuis `b3d1de5a8937ef5b56dc6e2260839acf46536a50` (main, PR #68). Tous les exemples et mesures proviennent de données fictives.

## Parcours joueur

Depuis le tableau de bord, ouvrir **Sessions**, ou **Mon espace → Mes sessions** dans le menu. La liste présente dix sessions par page, de la plus récente à la plus ancienne. Les indicateurs et les tendances portent sur toute la sélection. Filtrer sur 7, 30 ou 90 jours glissants ou sur tout l’historique, puis sur le type de jeu. Le filtre retient la fin de la session et inclut son début, même en dehors de la période.

Le détail regroupe la frise, le journal, les séries maximales, la progression et les tableaux par brawler, mode, carte et coéquipier. **Comparer** sélectionne une première session. Choisir ensuite une autre session, y compris sur une autre page ou période. Le face-à-face donne les effectifs et les écarts de niveau observés. **Télécharger le PNG** crée un fichier local de 1 080 × 1 080 depuis le détail individuel.

| Captures | Mobile | Bureau |
| --- | --- | --- |
| Liste | [390 px](liste390.jpg) | [1 280 px](liste1280.jpg) |
| Détail | [390 px](detail390.jpg) | [1 280 px](detail1280.jpg) |
| Comparaison | [390 px](duel390.jpg) | [1 280 px](duel1280.jpg) |

Exemples de partage [Trophées](detail.png) et [Classé](classe.png). La barre fixe apparaît une fois dans les captures pleine page du détail.

## Méthodes et limites

- Une session regroupe les horodatages UTC successifs distants de moins de 30 minutes. Affichage en heure de Paris. Les changements de date et de mode ne coupent pas la série. La durée inclut les pauses internes et exclut le temps inconnu avant et après les horodatages. Une seule partie donne une durée inconnue.
- Pour les minutes fictives 0, 5, 28, 58, 97, 142, les seuils de 20, 30, 45 minutes produisent respectivement **5, 4, 2 sessions**. Les groupes de 30 minutes contiennent 3, 1, 1, 1 parties. Ce compromis sépare une pause exacte de 30 minutes tout en conservant celle de 23 minutes. L’échantillon ne démontre aucun seuil optimal.
- Une interruption de collecte peut séparer des parties liées ou cacher une pause. Les pages et le PNG signalent les archives partielles. Les entrées non datées sont comptées à part pour le profil. Une arrivée tardive peut modifier le groupe et son URL, fondée sur le premier horodatage.
- Les catégories suivent les règles de l’archive. Plusieurs types donnent une session mixte. Les parties hors trophées et hors classé restent dans « Autres ». Le taux utilise V / (V + D). Sans décision, il reste indisponible. Une égalité ou un résultat inconnu interrompt les séries et laisse le solde V − D inchangé.
- Le cumul des trophées part d’une variation nulle et porte sur les seules parties identifiées à trophées. Il disparaît si une variation manque. Les courbes avancent par partie. Aucun total de compte n’est reconstitué.
- L’ELO exige une partie classée et deux observations strictement avant et après la session, à 15 minutes au plus de chaque borne. La saison doit être connue et identique sur tout l’intervalle et les valeurs renseignées. Les bornes de relevés compactés sont prises en compte. L’écart peut inclure des parties absentes du journal.
- Comparaison des moitiés par nombre de parties, hors partie centrale impaire, avec au moins 3 décisions par moitié. Taux par temps écoulé sur [0,15[, [15,30[ et 30 minutes ou plus. Les meilleurs taux par brawler et mode exigent 5 décisions. Une partie peut compter pour plusieurs partenaires ou brawlers.
- Régularité par médiane et étendue des taux de 3 sessions ou plus comptant chacune 5 décisions au minimum. Les 5 dernières sessions sont comparées aux 5 précédentes avec au moins 10 décisions par bloc, en pondérant par partie décisive. Le choix du mode, des adversaires et de la composition peut influer sur les écarts. Aucune conclusion sur la fatigue ou le tilt.

## Architecture et confidentialité

`app.play_sessions.report(path, tag, days=30, kind="", page=1, keys=(), now=None)` est réutilisable sans HTTP. Avec une ou deux clés, il renvoie le détail ou la comparaison dans la même transaction SQLite en lecture seule. Sans clé, il renvoie la liste et les tendances. Les méthodes de segmentation, de calcul et de ventilation peuvent être testées séparément. La clé primaire existante du journal associe le profil et une clé chronologique `time:` en UTC à six décimales. Aucune migration, table, tâche planifiée, requête Supercell ou mise en cache supplémentaire.

Les routes `/sessions-jeu`, `/sessions-jeu/{key}` et `/sessions-jeu/{key}/resume` utilisent le profil principal obtenu côté serveur. Un tag passé en paramètre ne change pas le joueur. Connexion et profil actif sont obligatoires, y compris à chaque export. Les réponses privées interdisent la mise en cache. Les partenaires sont issus de l’équipe identifiée sans ambiguïté et filtrés avec la règle de retrait existante. Le navigateur reçoit sur demande une projection par liste blanche sans noms ni tags pour le PNG. Aucun lien public. Le fichier contient l’heure et les statistiques, qui peuvent être reconnaissables. Un fichier déjà téléchargé ne peut être révoqué.

**Portée du contrôle d’accès** — le suivi d’un profil principal ne prouve pas sa propriété. Deux comptes suivant le même tag peuvent reconstruire les mêmes statistiques d’archive. Le futur adaptateur Discord devra autoriser le demandeur avant tout appel, revérifier les retraits et exposer uniquement les champs autorisés. Ne jamais publier le rapport détaillé brut dans un salon. Aucun changement du bot dans ce sprint.

## Mesures synthétiques

Médianes en millisecondes de cinq exécutions après une chauffe, sous Windows, avec d’autres tests en parallèle. Temps du service Python, SQLite et décodage inclus, hors HTML, réseau et création des fixtures. Groupes de 12 parties espacées de 4 minutes, démarrages espacés de 90 minutes, deux relevés ELO par groupe, changement de saison toutes les 500 sessions. Détail de la dernière session et comparaison avec la première.

| Parties | Toutes | 30 jours | Détail | Comparaison |
| ---: | ---: | ---: | ---: | ---: |
| 1 000 | 38,1 | 35,7 | 4,3 | 5,9 |
| 10 000 | 361,4 | 221,6 | 6,5 | 6,5 |
| 50 000 | 2 361,7 | 393,9 | 9,1 | 12,4 |
| SELECT par appel | 4 | 4 | 3 | 4 |

Avec 50 000 parties, les maxima mesurés sont respectivement 2 579,2 / 467,8 / 15,3 / 15,6 ms. Limiter la lecture des relevés aux fenêtres de comparaison a ramené les médianes de 71,4 à 9,1 ms et de 64,4 à 12,4 ms pour le détail et le duel. Les temps varient selon le poste et la charge. L’écran de choix d’une seconde session lit également la session sélectionnée en nombre constant de requêtes.

La vue complète recalcule chaque session pour préserver la validité des agrégats. La pagination limite le rendu, pas ce calcul. La liste charge les relevés classés du joueur en un lot. Mesurer la concurrence et les journaux avec des équipes plus grandes avant d’envisager une matérialisation avec invalidation lors des corrections et retraits.

## Résultats de recette

- Suite Python complète sous Windows lancée avant la dernière optimisation ELO, 809 réussites et 4 exclusions en 433,58 s. Deux tests de liens symboliques indisponibles et deux tests systemd restent à vérifier sous Linux dans les suites offsite_backup et offsite_recovery. Un avertissement de dépréciation Starlette concerne httpx.
- Sur la version finale, 12 tests de sessions et 4 scénarios de recette ou de volume réussis, dont le contrôle des relevés compactés ajouté après la première suite. Les contrôles couvrent entre autres le passage de minuit, les données manquantes, les filtres, les changements de saison, le retrait et l’export privé.
- Six tests Node réussis. Vérification syntaxique du script PNG. Scénarios Edge de marque et rapports hebdomadaires existants réussis sur fixtures.
- Edge sur les pages finales, 6 vues × 6 largeurs (320, 390, 430, 768, 1 280 et 1 920 px), sans débordement horizontal ni exception JavaScript. Vérifications du menu mobile, du détail des coéquipiers, du raccourci et des courbes. Deux téléchargements PNG contrôlés à 390 px, puis simulation de refus HTTP sans nouveau téléchargement. Cette émulation ne remplace pas un essai Safari sur appareil physique.

## Reproduire la recette

Depuis la racine du worktree, avec les dépendances de test, Node, playwright-core et Edge installés. Utiliser un environnement de test sans configuration de production. Les fixtures HTTP FastAPI et SQLite sont temporaires. Le navigateur rejoue les pages générées et intercepte les ressources externes. Le dossier de sortie doit rester hors du dépôt.

```powershell
python -B -m pytest -p no:cacheprovider -q -rs
node --test tests/test_insights.cjs tests/test_analytics_script.cjs
$env:PYTHONPATH = "tests"
$env:V3_OUT = Join-Path $env:TEMP ("bst-v3-" + [guid]::NewGuid())
python -B -m pytest -p no:cacheprovider -p conftest -q -s docs/product-analytics-v3/recette.py tests/test_play_sessions.py
node docs/product-analytics-v3/recette.cjs
```

Les captures et exemples de ce dossier sont exclus du contexte de construction Docker par la liste d’inclusion existante.

## Pistes esport

1. Évaluer le seuil de pause sur des plages de jeu annotées volontairement par les joueurs et mesurer les erreurs de séparation.
2. Comparer les compositions à mode, carte et saison comparables, avec effectifs et intervalles de confiance pour éviter de surinterpréter un petit échantillon.
3. Exiger un consentement explicite et révocable avant toute vue partagée d’équipe. Vérifier la propriété du compte de jeu avant d’ouvrir l’accès à une intégration externe.
