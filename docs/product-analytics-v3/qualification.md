# Qualification Analytics V3 avant PR vers dev

[Galerie hors ligne](galerie.html) · [Procédure d’intégration, de sauvegarde et de retour arrière](livraison.md) · [Méthodes statistiques](README.md)

## Contrôle Git

Worktree indépendant bstracker-product-analytics-v3 sur `feature/product-analytics-v3`, propre à l’ouverture au SHA `60cb37e04dbdbf14e8f4e47ebe7a9d7c62dcf7e7`. Les contrôles après correction portent sur le code applicatif `fcad8917a8e14f12ba65cbcf4610e2e8e6bd6471`. Le commit de qualification suivant ne contient que des documents et des tests de recette hors application.

| Référence après fetch | SHA |
| --- | --- |
| origin/main, production annoncée | `b3d1de5a8937ef5b56dc6e2260839acf46536a50` |
| origin/dev | `643d69d152bee62377b1e0964ef9b2daabc737d1` |
| API Discord V1.2, introduction | `079b4da641ece9f523a7a77be6810d4cedf091a4` |
| feature/discord-bot-v1 locale, documentation V1.3 | `759bb3377ce1b7887a4a6a1559350721edb62382` |

Dev est ancêtre de main. Un commit de fusion les sépare et leurs arbres sont égaux. Le candidat descend de main. Aucun besoin de PR intermédiaire de synchronisation tant que ces références restent identiques. La branche V3 n’est pas publiée.

### Discord

Il n’existe pas de branche distante nommée V1.2 dans les références récupérées. L’analyse utilise le commit d’introduction de l’API V1.2 et la pointe locale plus récente. Leur code applicatif Discord est identique. Simulation Git par `merge-tree` sans intégration, sans changement de branche et sans toucher au worktree Discord. Le seul chemin commun modifié est `app/main.py`. Les ajouts enregistrent des routeurs différents. L’API interne `/internal/discord/v1/{command}` n’expose pas les pages privées V3. Les quotas de l’API Discord et les limites V3 sont indépendants. Avant leur future cohabitation, vérifier les deux routeurs, les retraits, les autorisations et la charge cumulée dans un environnement de recette distinct. Aucune exécution combinée ici.

## Corrections et confidentialité

1. Les clés de session sont des horodatages. Après remplacement du profil, un ancien lien ne donne accès qu’au profil principal courant. Si une session existe au même instant pour ce nouveau profil, l’ancien bouton pouvait télécharger le mauvais rapport. Le navigateur précise désormais le profil attendu dans l’en-tête de la demande d’export. En cas d’écart, refus HTTP 409 et réponse non stockable. Cet en-tête ne confère aucun droit. Le serveur détermine toujours le profil depuis la session de compte.
2. Les lectures web sont bornées par processus à deux calculs V3 simultanés, dont un seul historique intégral. En surcharge, retour immédiat HTTP 503 avec Retry-After de 5 secondes. Un contrôle de progression SQLite interrompt les lectures trop longues après un budget de 10 secondes, sans renvoyer de rapport partiel. Les emplacements sont libérés même après exception. Le code V3 reste synchrone dans le pool de threads FastAPI. Aucune modification du nombre de workers, du collecteur ou de la base.

Les tests vérifient les URL directes de détail, comparaison et export avant connexion, sans profil, après remplacement et après déconnexion. Les paramètres de tag étrangers ne sélectionnent pas un compte. Les partenaires retirés sont masqués dans les tableaux. Le retrait du profil bloque les nouvelles demandes d’export. Le PNG anonyme est construit par le navigateur à partir de statistiques autorisées. Le profil actif reste visible dans la navigation privée. Ni le fichier déjà téléchargé, ni la page déjà affichée ne peuvent être effacés à distance. Le suivi du tag n’est pas une preuve de propriété du compte de jeu. Un lien identique ouvert après remplacement est résolu dans le nouveau contexte. Aucun lien public n’est généré.

## Cohérence V2.1 et archives partielles

Sur les mêmes 192 parties fictives dans une fenêtre de 7 jours, le tableau et les sessions comptent 103 victoires, 60 défaites, 15 égalités et 14 résultats inconnus. Le taux de 63,2 % porte sur les 163 décisions. Le zéro mesuré est distinct d’un taux indisponible. Le test de frontière confirme la différence volontaire de période. Si deux parties encadrent la limite, le tableau retient une partie et V3 retient les deux lorsque la session se termine dans la période. Le tableau peut aussi regrouper les variantes Survivant. Les variations cumulées de matchs à trophées ne sont pas un écart de deux relevés de compte.

La liste, le détail, le face-à-face et les PNG indiquent la couverture partielle. Le texte explicatif décrit les interruptions, la durée observée et les horodatages exclus. Les échantillons sont affichés, aucune cause de variation n’est inférée. Les mesures d’ELO exigent une saison connue et des observations proches de part et d’autre. Les sessions restent des reconstructions.

## Charge locale

Médianes du service en millisecondes, 5 mesures après chauffe, deux relevés ELO par groupe, SQLite synthétique. Le temps de rendu et le réseau sont exclus de ce tableau.

| Parties | Toutes | 30 jours | Détail | Comparaison |
| ---: | ---: | ---: | ---: | ---: |
| 1 000 | 34,8 | 34,4 | 4,0 | 5,9 |
| 10 000 | 319,9 | 217,8 | 5,3 | 4,6 |
| 50 000 | 1 926,6 | 333,8 | 7,7 | 10,1 |

Les nombres de SELECT du service sont respectivement 4, 4, 3 et 4 aux trois volumes. Le filtre complet recalcule chaque session pour les agrégats. Pas de cache persistant.

### Concurrence HTTP simulée

Un seul processus ASGI en mémoire, cookies de recette, 50 000 parties générées en plus de la fixture du compte, sans réseau ni proxy, aucun appel de collecte pendant les mesures. Les tests de régression pouvaient tourner simultanément. Il s’agit d’observations locales, pas d’une estimation de capacité du VPS.

- Avant correction, quatre requêtes intégrales aboutissaient en 13,779 à 13,966 s chacune. La requête isolée prenait 4,698 s. Le retard maximal observé sur dix réveils de la boucle, espacés de 50 ms, était de 74 ms.
- Dernière passe après correction, 1,712 s en isolé. Sur quatre demandes, une réponse 200 en 1,974 s et trois 503 en 36 à 38 ms. Pendant le calcul, le détail répond en 47 ms et la ressource CSS en 232 ms. Retard maximal échantillonné de 15 ms.
- Sur huit demandes simultanées de la liste à 30 jours, deux 200 en 484 et 500 ms, six 503 en 66 à 89 ms. La demande suivante passe. **Le débit accepté en pointe est limité**. Vérifier la fréquence réelle des 503 sur une VM comparable avant production. Les limites s’appliquent à tous les comptes du processus.
- Le seuil SQLite est coopératif. Il ne garantit pas de borne stricte sur le traitement Python d’une ligne, les attentes de verrou, la fin des agrégats ou le rendu HTML. Des rafales successives peuvent encore consommer du CPU. Le test n’établit pas l’impossibilité de saturation. Docker démarre un seul worker Uvicorn. Ne pas multiplier les workers sans étudier la duplication de la collecte.

## Tests réellement exécutés sous Windows

- Première suite sur le candidat avec optimisation ELO, 810 réussites, 4 exclusions, 1 avertissement en 419,45 s.
- Suite complète après les corrections de qualification, 811 réussites, 4 exclusions, 1 avertissement en 419,32 s. Même avertissement de dépréciation Starlette/httpx.
- Ciblage complémentaire reproduit avec le bloc ci-dessous, 21 réussites et 1 avertissement en 40,67 s. Ce nombre inclut les tests de sessions déjà présents dans la suite générale.
- Node, six tests réussis, contrôle syntaxique de play-sessions.js réussi. Edge hors ligne, deux marques, 18 exports hebdomadaires et 36 combinaisons de vues V3 sur 320, 390, 430, 768, 1280 et 1920 px. Sur mobile, contrôle des deux PNG de 1080 × 1080, de l’en-tête du profil et de l’absence de nouveau téléchargement après refus.
- Galerie locale, huit images et huit liens vérifiés dans Edge aux six largeurs, aucune ressource externe. Analyse syntaxique réussie des cinq blocs PowerShell et sept blocs Bash de la procédure. Aucune commande d’exploitation exécutée.

Pour répéter les scénarios synthétiques depuis la racine dans un environnement de test, avec les dépendances de développement, Edge et playwright-core disponibles et sans configuration réelle. Les mesures varient avec la charge. Lancer les commandes séparément et interrompre au premier échec.

~~~powershell
python -B -m pytest -p no:cacheprovider -q -rs
node --check app/static/play-sessions.js
node --test tests/test_insights.cjs tests/test_analytics_script.cjs
$env:PYTHONPATH = 'tests'
$env:V3_OUT = Join-Path $env:TEMP ('bst-qual-' + [guid]::NewGuid())
python -B -m pytest -p no:cacheprovider -p conftest -q -s docs/product-analytics-v3/qualification.py tests/test_play_sessions.py docs/product-analytics-v3/recette.py
node docs/product-analytics-v3/recette.cjs
~~~

## Reste à valider avant production

GO pour ouvrir la PR vers dev après accord de publication. Les tests Windows ne valent pas validation Linux. Aucun lancement des jobs GitHub, de Docker, de sauvegarde ou de reprise. Aucun contrôle sur serveur réel. Les quatre exclusions concernent les liens symboliques dans test_offsite_backup.py ligne 173 et test_offsite_recovery.py ligne 218, LoadCredential et les groupes de lecture systemd dans test_offsite_backup.py lignes 267 et 278. Exiger les résultats détaillés sous Linux, les trois jobs sur chaque PR, les protections GitHub, une mesure de charge réaliste et la vérification d’une sauvegarde récente avant bascule. Voir la [procédure](livraison.md).
