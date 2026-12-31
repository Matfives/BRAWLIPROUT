# Choix de stockage à valider

Le calendrier courant peut être remplacé par le prochain instantané. Le passé est irremplaçable sans archive. La seule entrée envisagée est une réponse déjà validée par le Map Center. Aucune collecte parallèle ni reconstitution des semaines précédentes.

| Critère | Table dans l’archive principale | SQLite dédiée | Fichiers locaux structurés |
| --- | --- | --- | --- |
| Débit et taille | Requêtes indexées et coût marginal faible. L’archive grossit à chaque nouvelle occurrence. | Index ciblé et taille mesurable séparément. Prévoir le journal WAL en plus. | JSONL compacté ou segments par jour. Déduplication et recherches temporelles plus coûteuses, index à maintenir. |
| Concurrence | Un seul écrivain en concurrence avec les joueurs. Les lectures restent possibles selon le journal. | Un écrivain indépendant, lecteurs concurrents en WAL. Stockage physique éventuellement commun. | Verrou, renommage, reprise des fins de fichier et compaction à concevoir. |
| Chiffrement et perte du VPS | La copie complète de la base pourrait embarquer la table, sous réserve de tester validation, anciennes versions et restauration. | Nouveau périmètre obligatoire pour la sauvegarde chiffrée hors site et la restauration. Une copie du seul fichier ouvert peut omettre le WAL. | Chiffrement de lots et manifeste de segments, contrôle des trous et de l’ordre à la restauration. |
| Anciennes images | Risque de schéma inconnu, migration ou suppression au retour arrière. | Une ancienne image ignore le fichier séparé si le volume est conservé. Une interruption de collecte subsiste. | Images antérieures indifférentes, format et lecteur à versionner. |
| Maintenance et perte | Moins de fichiers, impact commun d’une corruption ou restauration en arrière. | Opérations supplémentaires, principal danger d’oublier le second fichier. | Risque de lot manquant, divergence entre segments, index et révisions. |

**Recommandation proposée** — SQLite séparée sur volume persistant, hors répertoire de cache. Ne pas mettre en production avant une restauration vérifiée sur machine vierge. Aucune modification du schéma principal ou de la chaîne de sauvegarde dans cette PR.

## Du lot à l’occurrence

[history.py](history.py) utilise uniquement des lots fictifs. L’instant observé, les bornes, la première et la dernière observation sont des secondes Unix UTC. Une transaction immédiate sérialise chaque lot. Les relectures hors ordre sont refusées. Une plage de couverture regroupe les succès espacés d’au plus 900 s, sans stocker le JSON ni une ligne de lot à chaque passage. Ce seuil strict sert à éprouver les interruptions en laboratoire. Le calibrer avec la gigue réelle avant usage.

1. Dédupliquer les lignes identiques. Rechercher la période de règles (saison et version), le slot, le mode, l’ID ou le nom exact à défaut, le caractère spécial et les bornes. Garder la clé interne stable pour les corrections. Le mode numérique reste descriptif.
2. Avec un seul candidat et une seule fenêtre du même groupe dans le lot, accepter une correction de fin à début constant. Accepter un décalage de début de 900 s au plus avec fin inchangée, slot connu et observation récente. Consigner les anciennes valeurs uniquement lors d’un changement. Conserver les fenêtres concurrentes, les changements de mode ou d’ère et les rapprochements incertains séparément.
3. Sans slot, archiver sans prédire. Sans ID, un homonyme reste ambigu. Un renommage sans ID, une arrivée tardive d’ID ou le déplacement des deux bornes peut produire deux occurrences. Prévoir une file de revue avant toute consolidation. Ne pas fusionner automatiquement deux saisons. Le prototype exige des secondes entières et des indicateurs de saison ou d’événement spécial fournis par la fixture.
4. La provenance du laboratoire est toujours « fixture ». Pour une future intégration, identifier explicitement l’endpoint officiel, la version de normalisation et l’observation UTC, jamais le jeton, les en-têtes ou le compte du visiteur.

## Mise en service anticipée proposée, sans prédictions

- Après validation des droits, de l’architecture et du budget, créer un fichier versionné séparé et un interrupteur d’écriture initialement désactivé. Prévoir un test d’échec disque et un plafond de délai d’écriture. L’échec de l’historique doit laisser fonctionner les joueurs et le cache.
- Ajouter après accord une copie cohérente par l’API de sauvegarde SQLite, vérification d’intégrité, chiffrement et transfert hors site avec manifeste daté. Tester le déchiffrement en quarantaine, le schéma, les comptages, les dernières observations et les révisions. Restaurer sur le volume avant redémarrage, sans mélanger des journaux WAL de versions différentes. Fixer la perte admissible et la fréquence avec l’exploitant.
- Une fois ce test réussi, autoriser séparément l’alimentation et la seule écriture privée des réponses acceptées. Ne pas relire Supercell pour compenser une panne. Après redémarrage, rejouer au plus le dernier instantané intact avec son horodatage original si plus récent, et signaler les trous. Surveiller les pauses 429, l’espace, l’ancienneté du dernier lot, les conflits et le temps du cycle joueurs.
- Pour revenir en arrière, couper l’écriture, laisser finir la transaction, conserver le volume et les sauvegardes. Une image antérieure perd la coordination des nouveaux 429. Attendre la fin de la pause partagée avant reprise. Toute diffusion de prévisions demande une décision ultérieure.
