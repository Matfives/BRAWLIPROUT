# Analytics V3.1 — Résultats Survivant

Pour la future intégration Discord, réutiliser `app.battle_stats.battle_outcome(battle, event)` sur les deux objets bruts de chaque entrée avant de regrouper les modes. Les clés de sortie sont celles du tableau et `unknown`.

| Mode | victory | draw | defeat |
| --- | --- | --- | --- |
| soloShowdown | 1 à 4 | 5 | 6 à 10 |
| duoShowdown | 1 et 2 | 3 | 4 et 5 |
| trioShowdown | 1 et 2 | 3 | 4 |

La résolution existante privilégie event.mode, avec repli sur battle.mode si le mode manque, vaut unknown ou si showdown masque un format précis. Le mode générique seul ne permet pas de déduire le format. Hors des trois identifiants, conserver le résultat explicite reconnu de battle.result.

Seul battle.rank entier valide fait foi pour ces formats. Un rang manquant, booléen, textuel, flottant ou hors limites donne unknown, même en présence de battle.result. Le contrôle historique du trio écarte aussi une liste de plus de quatre équipes. Ne rien inférer des participants ou des trophées.

Agréger avec BattleResults.from_counts sur un Counter des résultats. Le volume inclut les quatre catégories. Le taux en pourcentage vaut 100 × V / (V + D), indisponible sans décision. Une égalité ou un inconnu interrompt les séries de victoires.

Les archives conservent le JSON initial dans battles.payload. La lecture recalcule les bilans sans migration. Les lives actifs sont recalculés au prochain journal disponible. Les bilans de live clôturés et les images déjà téléchargées restent figés.
