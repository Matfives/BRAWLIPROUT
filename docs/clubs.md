# Clubs et e-sport V1

## Usage et sources

Ouvrir `/clubs`, saisir un tag avec ou sans dièse puis consulter `/clubs/TAG`. Le profil public indique la date du relevé. Un compte peut mémoriser un raccourci et, indépendamment, activer le suivi. Quand plusieurs comptes suivent le même club, seul le retrait du dernier suivi arrête les relevés. La suppression d’un compte efface ses préférences par cascade. Les rôles du jeu sont affichés à titre informatif.

Le client serveur authentifié lit `GET /v1/clubs/%23TAG`. Le modèle public décrit le nom, le tag, la description, le type, les trophées, le seuil, l’identifiant d’emblème et les membres avec pseudo, tag, rôle et trophées. La liste intégrée évite un second appel à `/clubs/{clubTag}/members`. L’emblème utilise le modèle d’URL du CDN Brawlify à partir de badgeId, avec envoi du référent désactivé. L’affichage dépend de la disponibilité du CDN. Les codes de rôle inconnus restent lisibles tels quels.

- [Portail Supercell et gestion des clés](https://developer.brawlstars.com/#/documentation)
- [Modèles Club, Member et Player et coût de la requête membres](https://brawlstats.readthedocs.io/en/stable/api.html)
- [Catalogue des emblèmes Brawlify](https://brawlapi.com/)

Le portail officiel nécessite une consultation interactive. L’audit s’appuie aussi sur ces modèles et le code du client existant. Tests locaux sur réponses simulées uniquement. La clé reste côté serveur et son IP doit être autorisée. Aucune hypothèse de quota contractuel. Les champs facultatifs de rang et d’ELO proviennent de la série Classé V2, le prestige des derniers relevés par brawler. Aucun profil ou journal supplémentaire n’est demandé aux membres. Les données individuelles peuvent dater d’un autre relevé que la composition du club.

## Mesures

- Un suivi individuel correspond à un profil principal enregistré ou au tag historique configuré pour le collecteur. L’activité est la présence d’au moins une entrée datée dans le journal pendant la période. Un membre sans suivi actuel peut avoir des archives plus anciennes.
- Chaque entrée horodatée est une participation d’un joueur. Deux membres présents dans le même combat apportent deux participations. Le volume du tableau couvre tous les types. Seuls soloRanked et teamRanked alimentent le bilan Classé. Le taux collectif utilise la somme des victoires divisée par la somme des victoires et défaites. Un tiret indique une valeur inconnue ou un dénominateur nul. Les classements des brawlers, modes et cartes privilégient les victoires puis le volume.
- Le périmètre est celui des membres actuels. Des participations antérieures à l’arrivée au club peuvent y figurer. Les chiffres dépendent des archives disponibles. Aucun rapprochement de matchs entre tags.
- Les fenêtres glissantes sont de 24 heures, 7 jours ou 30 jours. Le total inclut les mouvements d’effectif. Sa variation utilise le dernier relevé à la date limite ou avant et le dernier disponible après cette limite. Après interruption, la référence peut donc être plus ancienne. Le classement individuel utilise les deux extrémités observées dans la fenêtre et seulement les membres présents aux deux dates. Aucun point antérieur au suivi n’est créé.
- Les événements et dates de présence sont calculés depuis les compositions complètes enregistrées. La première composition sert de référence. Une absence doit être confirmée au relevé valide suivant. L’heure de départ affichée est celle de cette confirmation. Un tag incohérent, une liste absente, des doublons, des champs membres manquants ou un décompte explicite incohérent font rejeter le relevé. Deux réponses successives tronquées mais structurellement valides restent difficiles à distinguer d’un départ réel.
- `app/club_stats.py` regroupe le bilan, les classements et les observations. La lecture des journaux, du classement et du prestige est groupée par ensemble de tags. L’historique des compositions est relu pour reconstruire les événements, avec un coût croissant dans le temps. Surveiller la durée et la taille des instantanés avant d’augmenter le plafond.

## Budget et régulation

| Variable | Défaut | Usage |
| --- | ---: | --- |
| BRAWL_CLUB_INTERVAL_MINUTES | 60 | Attente après chaque cycle, minimum 5 minutes |
| BRAWL_CLUB_USER_LIMIT | 3 | Clubs actifs par compte |
| BRAWL_CLUB_GLOBAL_LIMIT | 100 | Tags distincts actifs dans la base |

| Clubs distincts | Appels par cycle | Par jour à 24 cycles | Sur 30 jours |
| ---: | ---: | ---: | ---: |
| 1 | 1 | 24 | 720 |
| 10 | 10 | 240 | 7 200 |
| 50 | 50 | 1 200 | 36 000 |
| 100 | 100 | 2 400 | 72 000 |

Estimations hors recherches ponctuelles et redémarrages. Le processus Uvicorn unique lance un cycle indépendant au démarrage puis après chaque délai. Les appels clubs sont sérialisés avec une pause de 250 ms entre collectes. Un club actif sert son dernier relevé. Le cache en mémoire garde 256 clubs au plus pendant trois minutes utiles. La limite globale des recherches hors cache est de 30 par minute. Les tentatives d’activation sont limitées par compte à 10 par heure ou au plafond personnel si celui-ci est supérieur. Maximum de 30 favoris. Les quotas de suivi sont vérifiés en transaction SQLite. Le HTTP 429 suspend les appels clubs au moins jusqu’au délai Retry-After, avec 60 secondes par défaut. Les clubs reportés sont prioritaires au cycle suivant. Les limites en mémoire et les cinq derniers cycles sont propres au processus et repartent à zéro au redémarrage. Le suivi des profils conserve son délai de 900 secondes.

Administration → Tracking affiche les clubs et membres distincts suivis, les erreurs et les cycles. Administration → API distingue les recherches et collectes de clubs. Pour de futurs clubs partenaires, prévoir un pilote volontaire par lots de tags dédupliqués avec les profils principaux, un budget quotidien réservé, une file à faible priorité et un arrêt sur 429. Évaluer le gain de couverture et les journaux manqués avant d’étendre ce pilote.

## SQLite et exploitation

Les deux tables facultatives de la base principale sont créées en transaction à la première action sur une préférence. `club_preferences` utilise une clé compte et tag, deux indicateurs indépendants et une référence au compte. `club_snapshots` utilise une clé tag et date UTC avec un document JSON limité aux champs publics nécessaires. Les clés primaires WITHOUT ROWID couvrent les lectures. Les anciennes archives, y compris celles sans ces tables ou sans ranked_profile_points, restent acceptées.

Les sauvegardes automatiques, chiffrées et externalisées transportent le même instantané. Le validateur autonome vérifie les définitions SQL autorisées. La quarantaine conserve les favoris et compositions et désactive tout suivi de club. Après restauration, réactiver les suivis souhaités depuis les comptes rétablis.

Pour la future livraison groupée après validation, sauvegarder la base avant mise à jour. Actualiser le validateur sur le VPS depuis la révision approuvée avec la commande ci-dessous et utiliser cette même révision sur le poste de reprise. Conserver ce validateur même en cas de retour à une ancienne image.

```bash
sudo install -o root -g root -m 0644 app/sqlite_backup.py /usr/local/libexec/brawliprout/app/sqlite_backup.py
```

Suivre [le guide OVH](deploiement-ovh.md) avec le volume existant. Contrôler les nouvelles variables dans Compose, le premier cycle, les compteurs API puis effectuer un [essai de reprise isolé](plan-reprise-activite.md). Vérifier que les relevés et favoris sont présents et que le nombre de lignes de club_preferences avec tracking=1 vaut zéro en quarantaine.

## Validation locale

Depuis PowerShell à la racine, avec les dépendances de développement installées, les fixtures créent des bases temporaires et simulent les services.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_clubs.py tests/test_ranked_history.py tests/test_admin_v2.py tests/test_automated_backup.py tests/test_encrypted_backup.py tests/test_offsite_recovery.py
.\.venv\Scripts\python.exe -m pytest -q -rs
```

Les scénarios de chiffrement et HTTPS nécessitent age, age-keygen et OpenSSL dans le PATH. Les vérifications systemd nécessitent Linux.
