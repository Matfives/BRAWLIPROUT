# Analytics V3.2 · Daily Rush

Branche `feature/analytics-daily-rush` issue de `dev` au commit `3154ead`. Les périodes et les vues par défaut restent disponibles.

## Parcours

- Dans **Tableau de bord**, choisir **Aujourd’hui** ou **Hier**. L’écran réunit trophées nets, ELO, parties archivées, victoires, défaites, taux de victoire, courbe horaire et progression par brawler. Choisir **7 jours** pour retrouver la vue habituelle.
- Les filtres sont aussi disponibles sur les historiques du compte et du prestige, les fiches brawler, le Classé, les statistiques de modes et de cartes, ainsi que les sessions personnelles. Les pages de statistiques publiques conservent leur périmètre.
- Sous **Clubs → Évolution du club**, choisir une journée pour comparer les gains en trophées et en ELO. Le filtre **24 h** reste distinct. Ouvrir la couverture pour retrouver les membres sans écart calculable.

| Vues fictives | Mobile | Ordinateur |
| --- | --- | --- |
| Tableau de bord | [375 px](bord-375.png) | [1366 px](bord-1366.png) |
| Club | [375 px](club-375.png) | [1366 px](club-1366.png) |

Les captures représentent la journée de 25 heures du 25 octobre 2026 à Paris. Les deux heures locales de 02 h sont distinguées par CEST et CET. Le bilan individuel donne +84 trophées, −35 ELO et 14 victoires sur 21 résultats décisifs, soit 66,7 %.

## Conventions de calcul

**Journée civile.** Les paramètres `period=today|yesterday` et, pour les clubs et sessions, `days=today|yesterday`, utilisent le fuseau IANA du navigateur transmis par `tz`. Aucun fuseau n’est enregistré dans le profil. Le serveur utilise explicitement `Europe/Paris` si le paramètre manque ou est invalide. Les liens directs sans fuseau sont ajustés par le navigateur si nécessaire. Pour un club, le même fuseau s’applique à tous les membres. La journée commence à minuit local et finit à l’instant de la requête ou juste avant le minuit suivant. Chaque borne est convertie indépendamment en UTC, à la microseconde. Une page journalière visible vérifie le changement de date ou de fuseau toutes les 30 secondes et au retour de veille.

**Trophées.** SQLite enregistre surtout les changements. La référence est le dernier total connu à minuit, sinon le premier disponible ensuite. La variation exige deux instants distincts et une mesure dans la journée. La courbe ne trace que les points du jour. Une référence antérieure reste datée dans le détail et peut inclure des variations antérieures à minuit. Une absence de changement archivé ne prouve pas une stagnation. Les passages de prestige reconnus interrompent la courbe du brawler et empêchent de compter une remise à zéro comme une défaite.

**Classé.** Les bornes réelles de chaque relevé compacté (`recorded_at`, `last_seen`) sont retenues uniquement si elles appartiennent à la journée. Deux observations de même valeur peuvent établir un zéro. L’écart reste indisponible si un ELO manque, si la saison est inconnue ou change, ou si un seul instant est disponible. La courbe globale ne dépend pas des filtres de carte ou de coéquipier.

**Parties.** Le tableau de bord additionne les entrées datées de tous les modes. Les calculs communs `battle_outcome` et `BattleResults` conservent les règles Survivant. Le taux est égal aux victoires divisées par les victoires et défaites. Un dénominateur nul donne un tiret. Une session complète reste rattachée à son heure de fin et peut donc inclure des matchs de la veille. Les journaux peuvent être incomplets.

**Clubs.** Les classements portent sur les membres du dernier effectif archivé qui sont suivis individuellement et non retirés. Les écarts individuels de trophées sont prioritaires. À défaut, le premier et le dernier instantané de club de la journée peuvent servir si le membre est présent aux deux bornes. La source et les heures sont affichées. Les comparaisons ne garantissent pas des durées de suivi identiques. Les membres sans écart exploitable restent hors classement. Les égalités sont ordonnées par tag. Les totaux et les rangs de la table d’effectif restent les derniers connus.

## Périmètre et performances

Les vues journalières lisent les archives existantes sans collecte, migration ni appel Supercell. Sans instantané de club, la vue indique l’absence de données. Le tableau privé conserve le profil de la session même en présence d’un tag dans l’URL. Les pages de session restent privées et les tags retirés sont exclus. Aucun changement dans le collecteur, le bot, le Map Center ou les sauvegardes.

Mesures sur SQLite temporaire sous Windows, Python 3.14. Une lecture de chauffe puis 20 lectures, p95 au rang 19. Les temps comprennent le calcul Python et la lecture locale, hors rendu HTML, réseau et concurrence. Le scénario contient 30 membres suivis, 60 000 parties dont 4 500 dans la journée, 30 000 points de compte et 10 000 points de brawlers.

| Calcul | Médiane | p95 |
| --- | ---: | ---: |
| Tableau de bord journalier | 18,2 ms | 19,7 ms |
| Bilan classé individuel | 3,9 ms | 7,5 ms |
| Rapport de club sur 30 membres | 49,0 ms | 66,8 ms |

La clé primaire des parties borne la lecture des données JSON. Les relevés des membres sont lus par lots. Les recherches d’antériorité des trophées peuvent encore parcourir l’historique du joueur, notamment pour retrouver un prestige connu. Ces mesures locales ne prédisent pas la latence en production.

## Qualification

- Suite Python du site sous Windows, 957 réussites et 27 cas ignorés. Relance des trois modules utilisant le simulateur HTTPS avec OpenSSL dans le PATH, 48 réussites dont 16 cas précédemment ignorés. Après rapprochement des identifiants JUnit, **973 tests distincts réussis, 11 ignorés et aucun échec**. Avertissement de dépréciation Starlette TestClient.
- Les 11 cas restants concernent cinq mesures Discord sur activation explicite, l’intégration Discord avec son environnement dédié, Caddy, deux tests de liens symboliques et deux tests Linux/systemd.
- Les 11 tests Python Daily Rush couvrent minuit à la microseconde, les changements d’heure, les fuseaux, les relevés compactés, les saisons, les écarts positifs, négatifs et nuls, les profils retirés, les droits et l’absence d’appel Supercell dans les vues testées.
- 8 tests JavaScript réussis, dont le changement de fuseau, le passage de minuit et la limitation du paramètre aux liens internes. 22 contrôles de la qualification Analytics V3 réussis, y compris les sessions privées et les charges. 75 tests unitaires hors ligne du bot réussis. Ces suites ne sont pas additionnées au total Python du site.
- Edge a vérifié les deux largeurs, les liens journaliers, le formulaire Classé et l’absence de débordement horizontal du document. Aucune erreur JavaScript observée.
- Les essais utilisent exclusivement des données fictives. Aucun test sur un VPS, aucune mesure en production.

Pour reproduire depuis la racine avec les dépendances de développement, Edge et `playwright-core` disponibles, utiliser un répertoire temporaire dédié à `RUSH_OUT`. Les fichiers HTML rendus par les fixtures restent locaux. Le script de capture bloque les ressources externes. Il vérifie huit pages à 375 × 812 et 1366 × 900 avant les captures longues.

```powershell
python -m pytest tests -q -rs
node --test tests/test_insights.cjs tests/test_analytics_script.cjs tests/test_daily_rush.cjs
$env:PYTHONPATH = "tests"
$env:RUSH_OUT = Join-Path $env:TEMP "bstracker-daily-views"
python -m pytest -q tests/test_daily_rush.py
python -m pytest -p conftest -q -s docs/analytics-v3.2/mesures.py
node docs/analytics-v3.2/captures.cjs
```
