# BSTracker V2.1 — Recette locale et intégration

## Parcours vérifiés

À partir de `6b77ae2`, sur données fictives en local. Edge a affiché 66 états à 320, 390, 430, 768, 1280 et 1920 px. Aucun débordement horizontal du document ni lien d’ancrage local sans cible. Les 283 couples méthode et URL internes des liens et formulaires correspondent à des routes. Cette vérification de routage ne soumet aucun formulaire. Pour le compte fictif avec historique, 227 liens internes ont aussi été ouverts avec le client de test, dont trois avec redirection. Tous ont abouti à une réponse HTTP 200 avec les ancres attendues.

Contrôles au clavier de la recherche, du menu mobile, des périodes, des relevés et du raccourci vers les parties. Sur la fiche, les trois accès aux statistiques mesurent au moins 44 px de haut. Vérification du retour personnel, du classé consulté, des favoris, du pied de page au-dessus de la barre fixe et de la confirmation de remplacement.

- [Fiche visiteur](guest390.jpg) et [consultation d’un autre joueur avec suivi actif](rich-visitor390.jpg)
- [Menu mobile pendant la consultation](menu390.jpg)
- [Tableau de bord mobile](rich-dashboard390.jpg) et [bureau](rich-dashboard1280.jpg)
- [Courbe sur 30 jours avec huit points retirés du jeu de test](curve1280.jpg)

Les jours intermédiaires sans mesure gardent le dernier total de trophées ou de prestige. Les mini-courbes de parties et de taux reviennent visuellement à zéro pour les jours vides. Un taux sans décision reste indéfini dans les calculs. Aucun relevé artificiel dans le tableau ou les infobulles. Une série entièrement absente reste indisponible. Les ruptures de saison du classé restent distinctes.

Les [scénarios V2](../product-ux-v2/README.md) couvrent les retraits indirects (BST-01), la confirmation Streaming et OBS (02), le journal classé filtré et paginé (03), les bornes des périodes (04), le dernier succès et les échecs de collecte (05), ainsi que le dénominateur des victoires (10).

La suite Python compte 798 réussites et quatre tests ignorés sur cette machine Windows (deux pour les liens symboliques, deux pour systemd). Un avertissement de dépréciation concerne le client de test Starlette avec httpx. Les cinq tests Node passent, ainsi que les scénarios navigateur de marque et de récapitulatif hebdomadaire.

## Réutilisation pour la future API Discord

| Besoin | Point d’entrée Python existant |
| --- | --- |
| Période, référence et évolution des trophées | `app.trophy_history.select_account_trophy_period` |
| Journal classé et filtres | `app.ranked_stats.read_ranked_report` |
| Résultats et parties décisives | `app.battle_stats.BattleResults` |
| Effectif, mouvements et bilan du club | `app.club_stats.roster`, `membership` et `report` |
| Récapitulatif hebdomadaire | `app.weekly.recap` |

La règle de retrait est centralisée dans `app.config.withdrawn` avec `BRAWL_WITHDRAWN_TAGS`. Normaliser les tags avec `normalize_tag` et vérifier le retrait avant lecture, y compris en cache, puis avant diffusion. Les requêtes SQL brutes ne bénéficient pas automatiquement du filtrage. Réutiliser `app.battle_participants.visible_entry` et `player_teammates` pour les joueurs imbriqués et les partenaires. Recalculer les listes et invalider les médias en cache après retrait. Ne transmettre que les champs publics nécessaires. Exclure archives brutes, favoris, objectifs privés, sessions et jetons OBS.

## Périmètre à relire

La référence locale `main` à `70d686b` est ancêtre de la branche. Avant la V2, `b7d5f78` et `ef8747c` incluent déjà les changements de préproduction de la PR 65. Relire en particulier la rotation des journaux dans `compose.prod.yaml` et les mentions de `app/templates/legal.html`. Vérifier de nouveau la divergence si la branche principale évolue.

Les captures V2 et V2.1, la galerie HTML, les archives de recette dans `docs/ux-v2` et les tests sont inutiles à l’exécution. Le contexte Docker exclut déjà ces fichiers. Conserver les preuves dans Git et ne pas les copier séparément au déploiement.
