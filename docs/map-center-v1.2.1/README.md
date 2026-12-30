# Map Center V1.2.1

**Validation humaine requise.** PR #83 en brouillon vers dev. L’interface lit le cache existant. L’alimentation automatique reste désactivée par défaut, le Classé indisponible et les prévisions absentes de l’application. Ni migration, ni modification des sauvegardes, ni lancement sur le VPS.

## Décisions

1. Confirmer dans le portail authentifié les types de modeId, les conditions d’archivage, de rediffusion des horaires et les droits des visuels. Le relevé du 30 décembre ne contient aucune carte future.
2. Valider le choix d’une base dédiée, sa rétention, sa fréquence de sauvegarde chiffrée hors site et une restauration complète avant d’y déposer des données irremplaçables.
3. Valider le budget Supercell cumulé et la priorité joueurs, puis autoriser séparément l’écriture privée et l’alimentation automatique. Aucun déploiement n’est inclus.
4. Exiger une source datée par saison avant le Classé et une évaluation prospective avant toute décision de publication d’estimations.

## Lecture

- [Contrat, observation et budget](contrat.md) · [Sources officielles et cinq trackers](recherche.md)
- [Stockage, reprise et démarrage proposé](architecture.md) · [Historique expérimental](history.py)
- [Détection de cycles](cycles.py) · [Méthode d’évaluation](evaluation.md) · [Maquette HTML privée des cinq états](etats.html)
- [Recette, tests et mesures](qualification.md) · [Script de mesure](bench.py) · [Fixtures et tests du laboratoire](test_lab.py)

## Interface sur données fictives

Les cartes proches de leur fin passent en premier. Un filtre par mode, le tri alphabétique, le décompte avec progression, les heures locales et l’agrandissement du plan permettent de choisir une partie. La fiche conserve le retour vers l’onglet et les filtres. Les maquettes expérimentales restent dans ce dossier.

[Mobile 320](captures/rotations-320.png) · [375](captures/rotations-375.png) · [390](captures/rotations-390.png) · [Fiche mobile](captures/fiche-390.png) · [Fiche ordinateur](captures/fiche-1440.png) · [Annonce fictive](captures/a-venir-1440.png) · [Sans annonce](captures/sans-annonce-1440.png)

![Aperçu de la recette fictive](captures/rotations-1440.png)
