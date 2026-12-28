# API de lecture Discord V1.2 · FastAPI

Les onze opérations GET sont implémentées dans [le routeur privé](../../app/discord_api.py) et [ses projections](../../app/discord_data.py). Voir la [recette locale et la préparation V1.3](integration.md). Les pages HTML de [joueurs](../../app/main.py) et de [clubs](../../app/club_pages.py) peuvent appeler le collecteur. Le bot ne doit ni les interroger, ni lire SQLite, ni consommer les sessions, les sources OBS ou la clé Supercell.

## Requêtes

Le préfixe `/internal/discord/v1/` est bloqué dans le Caddyfile local et absent du schéma OpenAPI. V1.3 ajoute aux onze lectures GET la sonde authentifiée `GET /internal/discord/v1/health` (204 vide, 404 si désactivée, 401 si clé invalide). Elle ne lit pas SQLite et ne consomme pas le quota métier. Voir les [contraintes Docker et le bilan de qualification](qualification.md). Le transport utilise HTTPS par défaut et autorise uniquement `http://app:8000` avec `BSTRACKER_PRIVATE_DOCKER=1` dans le réseau Docker privé, sans redirection, proxy d’environnement ou cookie. Réserver un jeton Bearer distinct à ce seul périmètre de lecture. Valider côté serveur avant toute recherche. Prévoir rotation et révocation. Interdire la journalisation des requêtes brutes, tags, en-têtes et réponses sur toute la chaîne.

```http
GET /internal/discord/v1/comparer?tag=2ABC123&tag2=8XYZ456 HTTP/1.1
Accept: application/json
Accept-Encoding: identity
X-BSTracker-Internal: discord-v1
Authorization: Bearer <jeton de service injecté>
Cache-Control: no-store
```

Entrée canonique sans dièse. Le bot applique [normalize_tag](../../app/config.py) avec suppression des espaces externes, majuscules, ajout du # si absent et contrôle de l’alphabet A–Z et 0–9. Pour les clubs, appliquer [club_tag](../../app/club_pages.py), soit 2 à 15 caractères hors #. Pour les joueurs, la limite de transport V1.2 est de 32 caractères hors #, supplémentaire à la règle de base du site. Refuser les doublons de paramètres, les paramètres inconnus et deux tags identiques dans une comparaison. Aucun identifiant Discord transmis.

Retourner `Content-Type: application/json`, UTF-8, sans compression, au plus 65 536 octets, portés à 1 048 576 pour progression, profil-complet et recap, et `Cache-Control: private, no-store`. Pas d’enveloppe. Les [modèles du client](../../discord_bot/bstracker/models.py) font foi pour les clés, types et bornes. Depuis le répertoire du bot, exécuter `python -m bstracker schema stats` dans son environnement pour obtenir le schéma de cette réponse. Remplacer stats par tout autre nom de route. Les contraintes entre champs sont précisées ci-dessous et dans les validateurs Python.

| Code | Signification et comportement |
| --- | --- |
| 200 | Objet public filtré. Une ressource connue sans partie garde un tableau vide ou un bilan nul selon la disponibilité. |
| 400 / 422 | Paramètres invalides. Le client valide déjà les saisies. |
| 401 / 403 | Accès au service refusé. Ne jamais renvoyer le motif à Discord. |
| 404 | Tag inconnu, non publiable ou retiré. Même réponse pour les trois cas. Le client accepte aussi 410 comme absence. |
| 429 | Limite atteinte. Pas de nouvelle tentative automatique du bot. |
| 503 | Source ou contrôle de confidentialité indisponible. Aucun repli sur un ancien résultat. |

Toute autre réponse, erreur réseau, divergence de tag, clé imprévue, valeur invalide ou redirection bloque l’affichage. Les corps d’erreur ne sont pas repris. Délais de connexion de 2 s, total HTTP de 4 s et budget métier de 5 s incluant l’attente d’un des huit emplacements simultanés.

## Objets publics

Chaque objet identifié requiert `tag` canonique avec # et `visibility` égale à `public`. Les champs `name` et `observed_at` sont facultatifs. Utiliser uniquement le nom public issu du jeu. Renvoyer null si le libellé ne peut être publié. Aucun compte, email, texte libre de club, ID de session, lien fourni par un tiers, coéquipier ou document brut. Libellés de 1 à 128 caractères sans @, CR ou LF. Dates et heures ISO 8601 avec fuseau, entre 2000 inclus et 2100 exclu. Donner la date de la source, jamais l’heure de génération en remplacement. Pour un bilan, indiquer le dernier relevé connu du périmètre ou null.

Les nombres de parties, trophées et niveaux sont des entiers entre 0 et 10¹². Les écarts sont signés. Champ optionnel absent ou null signifie indisponible. Un bilan `results` présent a les quatre compteurs obligatoires `wins`, `losses`, `draws`, `unknown`. Leur somme donne le volume. Le taux suit [BattleResults.winrate](../../app/battle_stats.py), soit 100 × victoires / (victoires + défaites). Sans partie décisive, laisser le taux indisponible. Ne jamais transformer un placement en victoire.

Exemple fictif d’une réponse profil partielle

```json
{
  "visibility": "public",
  "tag": "#2ABC123",
  "name": "Nova",
  "observed_at": "2026-12-26T17:00:00Z",
  "trophies": 45600,
  "record": null,
  "level": 178,
  "club": "Éclipse",
  "victories_3v3": 6240
}
```

## Routes et calculs du site

Chaque route prend `tag`. Seule la comparaison prend aussi `tag2`. Historique requiert `page` et `limit`, progression requiert `period`. Ajouter les champs ci-dessous à l’objet public, sauf pour la comparaison qui renvoie un conteneur. Les tableaux présents doivent être des listes, jamais null.

| Route | Réponse et source |
| --- | --- |
| `profil` | `trophies`, `record`, `level`, `club`, `victories_3v3`, `solo_wins`, `duo_wins`, `avatar_id`, `prestige`, `rank`, `elo` et `unlocked` facultatifs. Lire le dernier profil public autorisé déjà disponible dans [collection](../../app/collection.py) et les points de trophées disponibles. Ne jamais déduire un record d’un relevé isolé. |
| `stats` | `results` tous types sur sept jours glissants comme [Dashboard](../../app/dashboard.py). `first` et `last` indiquent les extrémités réelles des parties archivées, toutes deux absentes si inconnues. `picks` contient au plus trois objets {name, games} par volume décroissant à trophées. `modes` contient au plus trois objets {name, results} à trophées par taux puis volume décisif, avec le seuil des récaps côté serveur. Regrouper les formats Survivant. Les choix multiples ne s’additionnent pas pour recomposer le total. |
| `ranked` | `first` pour le début des archives classées et `top` pour les palmarès de ce périmètre. `rank`, `elo`, `observed_at` issus de [ranked_history](../../app/ranked_history.py). `results` sur toutes les entrées soloRanked et teamRanked via [ranked_stats](../../app/ranked_stats.py). Calcul de `elo_delta` et `since` · comparer les deux extrémités exploitables des sept jours terminant au dernier relevé, uniquement si les saisons sont identifiées et identiques. Sinon null. |
| `historique` | `page`, `total` et `battles` obligatoires, de zéro à cinq entrées de [battle_archive](../../app/battle_archive.py), plus récentes d’abord. Pour chacune, `outcome` obligatoire parmi victory, defeat, draw et unknown. Champs facultatifs `at`, `mode`, `map`, `brawler`, `placement`, `delta` de trophées. |
| `recap` | Utiliser [weekly.recap](../../app/weekly.py) pour les trophées de la dernière semaine terminée, lundi inclus au lundi suivant exclu en Europe/Paris. `monday` obligatoire au format AAAA-MM-JJ. `results`, `trophy_delta`, `streak`, `favorite`, `trend.trophies` facultatifs. Deux points exploitables pour un écart, avec référence antérieure au lundi si disponible. |
| `club` | `active` pour le nombre de membres actifs sur sept jours, `leaders` pour les trois premiers membres publiables par trophées. Dernière composition archivée, `trophies` officiel masqué en présence d’un retrait, `members` effectif visible, `required` seuil d’entrée, `delta_7d` via [select_account_trophy_period](../../app/trophy_history.py) si tous les points sont publiables. Ne pas sommer les trophées des membres pour reconstituer le total officiel. |
| `classement` | `members` obligatoire, de zéro à 50 membres publics distincts, chacun avec visibilité, tag, nom et trophées facultatifs pour les deux derniers champs. Date de composition commune. Appliquer les retraits avant transmission. Le bot trie et pagine. |
| `comparer` | Uniquement `players`, tableau obligatoire de deux objets profil dans l’ordre exact des tags. Lire les deux sous la même politique de visibilité. Si un seul manque, refuser toute la comparaison. |
| `profil-complet` | Objet profil étendu avec `first`, `trend`, `results` tous types, `top`, `allies` et `recent` sur toutes les archives disponibles. Aucun journal brut. |
| `progression` | `period` obligatoire et identique à la requête. `first`, `trend`, `results`, `gains` et `losses` facultatifs. Gains et pertes sont les deux sommes positives des variations renseignées des parties à trophées, séparées par signe. Elles peuvent différer de l’écart entre relevés du compte. |
| `brawlers` | `first` et `fighters` obligatoire pour ce dernier, même si vide. Derniers trophées par brawler, écart entre relevés exploitables et résultats archivés sur la période de suivi. Le bot trie les lignes. |

## Pagination et périodes

- `GET /internal/discord/v1/historique?tag=2ABC123&page=373&limit=5` renvoie la page 373 avec un entier `total` avant découpage. Exemple pour 1 861 parties, une seule entrée sur cette page. Indexation à partir de 1, jusqu’à 1 000 000, total de 0 à 5 000 000. La première page vide est valide si le total vaut zéro. Rejeter une page hors plage, un total excessif ou une limite différente de 5. Garantir un ordre déterministe par date UTC décroissante, puis identifiant stable. Compter et sélectionner dans la même lecture cohérente. Lire uniquement les cinq charges utiles nécessaires. Prévoir un curseur ou un instantané opaque si les insertions entre deux clics ou le coût des pages profondes deviennent gênants. V1.2 relit chaque page et l’ordre peut changer.
- `GET /internal/discord/v1/progression?tag=2ABC123&period=90` accepte les chaînes `7`, `30`, `90` et `all`. Période glissante terminée au dernier relevé disponible ou intégralité du suivi. `first` indique le premier point ou événement réellement observé dans la période. Ne jamais reporter une valeur antérieure pour combler un trou. Pour le récap hebdomadaire uniquement, la référence UX V2.1 peut précéder le lundi et garde sa vraie date.
- Pour chaque PNG, le client vérifie à nouveau la même requête après composition. Les deux objets publics validés doivent être identiques. Si une nouvelle collecte ou un retrait les modifie, la réponse est refusée. Utiliser des fenêtres ancrées sur des relevés stables et des tris déterministes. Aucun horodatage artificiel de génération. Le journal sans PNG fait une seule lecture à chaque clic.

## Séries et agrégats imbriqués

`trend` contient des listes facultatives `trophies`, `prestige` et `elo`. Chaque point possède une date `at` et un entier `value`. `break_before` facultatif vaut faux par défaut. Exemple fictif avec changement de saison

```json
{"elo":[{"at":"2026-10-01T10:00:00Z","value":6120},{"at":"2026-11-02T18:00:00Z","value":4150,"break_before":true}]}
```

- Dates strictement croissantes, 4 000 points maximum **par série** et respect de la borne en octets. Reprendre [trophy_history](../../app/trophy_history.py), les trophées de prestige du compte et les relevés ELO existants. Marquer toute discontinuité de saison avant le premier point concerné. Sans continuité garantie, séparer les segments. Les courbes ne calculent pas de variation globale entre segments.
- Si le volume excède le budget, réduire par groupes chronologiques de points sur toute l’étendue en conservant premier et dernier points, extrema et côtés de ruptures dans l’ordre réel. Si impossible, laisser la série indisponible. Ne jamais tronquer au seul passé récent. Le tracé refait une réduction sur 120 intervalles horizontaux. Les dates restent les abscisses et les segments ne créent aucun relevé.
- `top` contient `fighters` (200 lignes maximum), `modes` et `maps` (10 chacun). Un brawler possède `name`, et éventuellement `trophies`, `delta` et `results`. Modes et cartes possèdent `name` et `results`. Pour les listes limitées, inclure leaders de volume **et** de taux parmi les lignes à dix résultats décisifs ou plus. Distinguer les cartes homonymes par mode. Ne jamais déduire une victoire d’un placement. Pour les agrégats détaillés, conserver le périmètre de la commande et les règles de sélection du site pour les duels et les formats Survivant.
- `leaders`, `members` du classement et `allies` sont des listes de membres publics avec `tag`, `visibility`, `name` facultatif, `trophies` et `results` facultatifs. Pour les coéquipiers, ne conserver que la propre équipe du joueur, identité par tag, au moins cinq parties communes et tri décroissant par nombre de participations. Au plus cinq coéquipiers et cinq entrées `recent` au format Battle. Le rapport affiche trois coéquipiers et quatre parties. Appliquer les oppositions avant de choisir les premiers.
- `avatar_id` désigne uniquement une ressource numérique présente dans l’inventaire local du bot. Les démonstrations utilisent des portraits locaux. Ne pas envoyer une URL ni confondre un identifiant officiel de profil et celui d’un brawler. En l’absence de correspondance vérifiée, retourner null.

## Condition préalable de confidentialité

1. Reprendre [les décisions de retrait](../rebranding/finalisation/droits.md) via `app.config.withdrawn` côté site avant toute lecture, même en mémoire, et avant sérialisation. La liste privée `BRAWL_WITHDRAWN_TAGS` reste côté site. Suspendre les lectures pendant une mise à jour ou une restauration tant que les décisions ne sont pas réappliquées. Si l’état du registre est incertain, fermer l’accès.
2. Contrôler chaque membre imbriqué, y compris les anciens instantanés de club. Supprimer toute entrée retirée avant tri. Si le filtrage ou la diffusion d’un agrégat est incertain, bloquer la réponse. Vérifier également les pages publiques de destination, notamment les clubs, avant activation.
3. Le bot ne conserve aucun résultat positif réutilisable. Chaque page fait une nouvelle lecture. Une absence est mémorisée 15 secondes par serveur et requête, au plus 512 entrées. Une erreur de navigation remplace la page par un message générique sans boutons. Un profil marqué retiré par erreur dans un 200 invalide toute la réponse.
4. Le client ne peut pas découvrir qu’un backend déclare public un joueur déjà retiré. Les réponses déjà reçues, captures et retraits intervenant après le dernier contrôle ne sont pas révocables par un cache. Tester les retraits en cours de navigation et documenter le traitement des copies déjà transmises avant ouverture.
5. Tests backend attendus sur données artificielles · absence d’écriture SQLite et d’appel Supercell, accès hors réseau privé refusé, retrait avant et après lecture, contrôle des deux ordres de comparaison, clubs filtrés, saisons, changement d’heure et conformité aux onze schémas.
