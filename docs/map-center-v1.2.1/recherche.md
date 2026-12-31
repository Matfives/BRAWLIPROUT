# Sources et limites de la recherche

Revue documentaire du 30 décembre 2026. Lecture de pages publiques uniquement. Les descriptions des opérateurs sont des déclarations de méthode, sans vérification de leur code ni mesure de leur justesse.

## Ce que publient les trackers

| Source | Comment lire le futur | Historique et limites |
| --- | --- | --- |
| [Brawlify, Events](https://brawlify.com/events) | La chronologie sépare les emplacements. Le site déduit des événements du cycle et les considère comme provisoires jusqu’au jeu. | Pas de seuil ni de formule précisés sur cette page. Une prévision affichée ne prouve pas une annonce API. |
| [BrawlHub GG, Maps](https://brawlhub.gg/maps/) | L’opérateur dit enregistrer les rotations de l’API officielle par emplacement puis prévoir après un cycle complet. | Il présente des historiques par emplacement. Il signale des emplacements fixes, des alternances de modes et un emplacement temporaire n° 55 à cadence de deux heures. Aucun de ces comportements ne doit être codé en dur. |
| [BrawlSignal, Events](https://brawlsignal.com/events) | Priorité déclarée aux annonces, sinon estimation marquée à partir du passé récent. | Page indiquant une vérification interne en août 2026. Les retours de 6 à 14 jours pour certaines listes quotidiennes et les durées variables des événements limités constituent des hypothèses à tester. |
| [BrawlTools, commande upcoming](https://docs.brawltools.net/books/commands/page/events-upcoming) | Publication du mode, de la carte et de son entrée en rotation. Mise à jour horaire du message. | La page ne détaille ni fournisseur ni méthode de prévision. La cadence du message ne renseigne pas celle de la source. |
| [BrawlCharts, Rotation](https://brawlcharts.com/rotation) | Addition du dernier début et de l’intervalle moyen entre apparitions sur les 30 derniers jours. | Calendrier de retours estimés et derniers passages. Une moyenne par carte peut masquer un changement de rythme ou plusieurs emplacements. |

## Quelle autorité retenir

Le [portail développeur](https://developer.brawlstars.com/#/documentation) est le point d’entrée pour vérifier le schéma authentifié. La revue n’a identifié ni calendrier officiel exhaustif de toutes les prochaines cartes, ni promesse d’horizon pour cet endpoint. Les [notes de février 2026](https://supercell.com/brawlstars/en/blog/release-notes/release-notes-february-2026/) et [d’avril 2026](https://supercell.com/brawlstars/en/blog/release-notes/release-notes-april-2026/) décrivent des évolutions de rotation et des événements limités. Les [notes historiques de mise à jour](https://supercell.com/brawlstars/en/blog/game-updates/legendary-update/) illustrent l’ajout d’un emplacement accueillant deux modes. Distinguer une période annoncée pour un événement de l’ordre exact des cartes.

Utiliser slotId comme clé de regroupement dans une période versionnée. Ni sa stabilité intersaison ni l’association permanente à un mode ne sont établies. Tracer les changements de durée, les alternances et les collisions. Comparer les prochaines observations autorisées aux horaires du jeu, en UTC.

Le [support officiel du Classé](https://support.supercell.com/brawl-stars/en/articles/intro-to-ranked.html) décrit un tirage de modes et de cartes. La [refonte publiée par Supercell](https://supercell.com/brawlstars/en/blog/release-notes/release-notes-ranked-rework-lumi-finx-2/) est une référence historique. Aucun inventaire complet applicable à la saison en cours n’a été confirmé. Vérifier la liste dans le jeu et les annonces officielles pour la même saison avec date d’effet et périmètre. Un tournoi, le journal d’un joueur ou une rotation trophées ne suffisent pas. L’onglet reste indisponible.

## Réutilisation

- Les [conditions Brawlify](https://brawlify.com/es-419/about/terms) restreignent la collecte automatisée sur le site et distinguent [BrawlAPI](https://brawlapi.com/). L’existence d’une API publique ne garantit ni une archive de toutes les occurrences ni les droits de republication des contenus.
- Parmi ces pages, des historiques sont consultables, mais aucun export complet de rotations assorti d’une licence de réutilisation adaptée n’a été confirmé. Pour les quatre autres services, demander avant tout import une autorisation couvrant extraction, rétention, dérivés, attribution et redistribution. Ne pas déduire une licence d’une page accessible.
- Vérifier les conditions du compte développeur, les [conditions générales](https://supercell.com/en/terms-of-service/) et la [politique de contenus de fans](https://supercell.com/en/fan-content-policy/). Conserver la mention d’indépendance, examiner l’usage non commercial, les droits sur les visuels et la diffusion éventuelle d’informations anticipées. Faire valider séparément l’archivage et l’affichage public.

Aucun jeu de données tiers importé, aucune nouvelle dépendance. Pour BSTracker, la seule entrée proposée est le lot normalisé déjà lu par le Map Center.
