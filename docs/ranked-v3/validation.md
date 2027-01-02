# Qualification de Ranked V3

## Vérifications

- **1 076 tests réussis, 7 ignorés, aucun échec** en 200,97 s. Les exclusions concernent cinq mesures volontaires, un test exigeant un environnement Discord distinct et un test Caddy. Un avertissement de dépréciation du client de test Starlette.
- Suite Linux dans un conteneur local Python 3.14 sans réseau à l’exécution, avec age et les dépendances de développement. Copie éphémère du worktree, aucune base du site. Lancement séparé de la suite Discord comme dans la CI.
- Sous Windows, les 79 tests Classé passent, dont 35 cas V3. Les tests vérifient les six séquences, les nuls, les fragments, les arrivées en désordre, les doublons à la collecte, les changements de participants et de choix, les frontières de période, de profil et de saison, le calcul des taux, les petits volumes, la pagination, les retraits, les routes, les deux états du flag, l’absence d’appel externe et la stabilité du fichier SQLite.
- Premier passage complet Windows avant les cinq derniers cas V3 · 966 réussites, 58 échecs, 43 erreurs, 9 ignorés. Les tests de sauvegarde rencontrent notamment des refus de création de liens physiques dans le bac à sable. Le passage Linux sert de référence. La découverte depuis la racine mélange deux conftest, employer les commandes séparées de la CI.
- Bot Discord · 75 tests unittest réussis. Frontend · 8 tests Node réussis et syntaxe du script V3 validée.
- Docker Compose local · vérification de la configuration résolue avec la valeur 0 par défaut puis 1 en surcharge. Aucun service du site démarré.
- Playwright avec Edge, requêtes interceptées sauf les [huit PNG autorisés](publication.md), réponses HTML FastAPI TestClient et ressources locales. Les cinq sections, un petit échantillon et une archive vide ont été vérifiés à 360, 390, 768, 1 024, 1 440 et 1 920 px. Aucun débordement horizontal du document filtres ouverts ou fermés, aucune erreur JavaScript. Ouverture au clavier, dépliage par espace, navigation dans le graphique par flèches et parcours tactile simulé jusqu’au matchup filtré par mode, carte et deux brawlers. [14 captures](README.md). Les vues longues mobiles utilisent une hauteur étendue pour placer la barre fixe en bas de l’image. Ce contrôle ne remplace pas un audit WCAG ni un test sur téléphone physique.

## Coût mesuré

Temps en millisecondes, sur cette machine Windows, avec Python 3.14, SQLite temporaire et le rendu complet de la route via TestClient. Une ouverture cache applicatif vidé, puis médiane de trois requêtes pour chaque onglet, sans navigateur ni latence réseau. L’OS peut déjà avoir les pages SQLite en mémoire.

| Manches | Vue d’ensemble à froid | Vue d’ensemble en cache | Matchups | Compositions | Historique |
|---:|---:|---:|---:|---:|---:|
| 10 000 | 477 | 14 | 30 | 44 | 37 |
| 50 000 | 2 273 | 10 | 48 | 57 | 35 |
| 100 000 | 4 754 | 11 | 74 | 92 | 39 |

Données **synthétiques uniquement**. Un joueur, quatre cartes, six compositions de base et des séquences complètes de deux ou trois manches avec durées, sans points ELO pour la mesure de charge. Le scénario de captures ajoute les profils et un fragment. Le benchmark vérifie la couverture de toutes ses manches. Les compteurs indiquent un défaut de cache suivi de douze accès en cache à chaque volume. Ces temps ne prédisent ni la charge d’une archive réelle très diverse ni le coût du partage de la base avec un collecteur actif.

## Fiabilité de la reconstitution

Le [scénario diversifié](publication.md) complète les deux essais suivants.

Le jeu nominal de 100 000 manches produit une couverture de 100 % sur des séquences construites pour respecter les hypothèses. Le test de sensibilité, distinct, crée 100 BO3 connus insérés en ordre inverse. Il conserve 60 séries complètes, en tronque 20, retire la deuxième manche de 10 autres avec un trou détectable et retire encore cette manche dans 10 cas où la cadence observée reste plausible. Ce dernier cas est un contre-exemple construit, sans fréquence mesurée dans le jeu.

| Résultat sur ce jeu de stress | Mesure |
|---|---:|
| Manches regroupées parmi les manches visibles | 180 / 240 (75 %) |
| Séries laissées non résolues | 30 / 100 |
| Scores exacts parmi ceux proposés | 60 / 70 (85,7 %) |
| Scores exacts parmi les séries d’origine | 60 / 100 |
| Faux scores 2–0 au lieu de 2–1 | 10 |
| Séries officiellement confirmées | 0 |

La confiance élevée est une convention de tri. Aucun taux de précision réel n’est établi. Un déploiement large devrait être précédé d’une comparaison indépendante avec des journaux annotés, par saison et niveau. Le biais des BO1 non identifiés peut surreprésenter les BO3 dans le taux par série.

## Reproduire depuis la racine

Avec les dépendances de développement du dépôt, age sous Linux et Playwright pour Node. Les sessions Discord utilisent leur propre environnement. Pour Edge, définir RANKED_BROWSER=msedge. Les HTML de qualification restent sous le cache pytest ignoré par Git.

```sh
python -m pytest tests -q -rs
(cd discord_bot && .venv/bin/python -W error -m unittest discover -s tests)
node --check app/static/ranked-v3.js
node --test tests/test_insights.cjs tests/test_daily_rush.cjs tests/test_analytics_script.cjs
PYTHONPATH=tests python -m pytest -p conftest docs/ranked-v3/qualification.py -s -q
node docs/ranked-v3/browser.cjs
```
