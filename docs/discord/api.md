# API de lecture Discord V1 · proposition backend

**Aucune de ces routes n’est livrée dans FastAPI pendant ce sprint.** Le contrat est préparé côté consommateur. Les pages HTML de [joueurs](../../app/main.py) et de [clubs](../../app/club_pages.py) peuvent appeler le collecteur. Le bot ne doit ni les interroger, ni lire SQLite, ni consommer les sessions, les sources OBS ou la clé Supercell.

## Requêtes

Ajouter au prochain sprint un routeur interne sous `/internal/discord/v1/`, inaccessible depuis les domaines publics. Autoriser uniquement GET sur les huit noms ci-dessous. Le transport du bot utilise une origine HTTPS configurée, sans redirection, proxy d’environnement ou cookie. Réserver un jeton Bearer distinct à ce seul périmètre de lecture. Valider côté serveur avant toute recherche. Prévoir rotation et révocation. Interdire la journalisation des requêtes brutes, tags, en-têtes et réponses sur toute la chaîne.

```http
GET /internal/discord/v1/comparer?tag=2ABC123&tag2=8XYZ456 HTTP/1.1
Accept: application/json
Accept-Encoding: identity
Authorization: Bearer <jeton de service injecté>
Cache-Control: no-store
```

Entrée canonique sans dièse. Le bot applique [normalize_tag](../../app/config.py) avec suppression des espaces externes, majuscules, ajout du # si absent et contrôle de l’alphabet A–Z et 0–9. Pour les clubs, appliquer [club_tag](../../app/club_pages.py), soit 2 à 15 caractères hors #. Pour les joueurs, la limite de transport V1 est de 32 caractères hors #, supplémentaire à la règle de base du site. Refuser les doublons de paramètres, les paramètres inconnus et deux tags identiques dans une comparaison. Aucun identifiant Discord transmis.

Retourner `Content-Type: application/json`, UTF-8, sans compression, au plus 65 536 octets, et `Cache-Control: private, no-store`. Pas d’enveloppe. Les [modèles du client](../../discord_bot/bstracker/models.py) font foi pour les clés, types et bornes. Depuis le répertoire du bot, exécuter `python -m bstracker schema stats` dans son environnement pour obtenir le schéma de cette réponse. Remplacer stats par tout autre nom de route. Les contraintes entre champs sont précisées ci-dessous et dans les validateurs Python.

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

## Routes et calculs à réutiliser

Chaque route prend `tag`. Seule la comparaison prend aussi `tag2`. Ajouter les champs ci-dessous à l’objet public, sauf pour la comparaison qui renvoie un conteneur. Les tableaux présents doivent être des listes, jamais null.

| Route | Réponse et source proposées |
| --- | --- |
| `profil` | `trophies`, `record`, `level`, `club`, `victories_3v3` facultatifs. Lire le dernier profil public autorisé déjà disponible dans [collection](../../app/collection.py) et les points de trophées disponibles. Ne jamais déduire un record d’un relevé isolé. |
| `stats` | `results` tous types sur sept jours glissants comme [Dashboard](../../app/dashboard.py). `first` et `last` indiquent les extrémités réelles des parties archivées, toutes deux absentes si inconnues. `picks` contient au plus trois objets {name, games} par volume décroissant à trophées. `modes` contient au plus trois objets {name, results} à trophées par taux puis volume décisif, avec le seuil des récaps côté serveur. Regrouper les formats Survivant. Les choix multiples ne s’additionnent pas pour recomposer le total. |
| `ranked` | `rank`, `elo`, `observed_at` issus de [ranked_history](../../app/ranked_history.py). `results` sur toutes les entrées soloRanked et teamRanked via [ranked_stats](../../app/ranked_stats.py). Proposition pour `elo_delta` et `since` · comparer les deux extrémités exploitables des sept jours terminant au dernier relevé, uniquement si les saisons sont identifiées et identiques. Sinon null. |
| `historique` | `battles` obligatoire, de zéro à 25 entrées de [battle_archive](../../app/battle_archive.py), plus récentes d’abord. Pour chacune, `outcome` obligatoire parmi victory, defeat, draw et unknown. Champs facultatifs `at`, `mode`, `map`, `brawler`, `placement`, `delta` de trophées. |
| `recap` | Utiliser [weekly.recap](../../app/weekly.py) pour les trophées de la dernière semaine terminée, lundi inclus au lundi suivant exclu en Europe/Paris. `monday` obligatoire au format AAAA-MM-JJ. `results`, `trophy_delta`, `streak`, `favorite` facultatifs. Deux points dans la semaine pour un écart. |
| `club` | Dernière composition archivée, `trophies` officiel, `members` effectif officiel, `required` seuil d’entrée, `delta_7d` via [club_stats.report](../../app/club_stats.py). Ne pas sommer les trophées des membres pour reconstituer le total officiel. |
| `classement` | `members` obligatoire, de zéro à 50 membres publics distincts, chacun avec visibilité, tag, nom et trophées facultatifs pour les deux derniers champs. Date de composition commune. Appliquer les retraits avant transmission. Le bot trie et pagine. |
| `comparer` | Uniquement `players`, tableau obligatoire de deux objets profil dans l’ordre exact des tags. Lire les deux sous la même politique de visibilité. Si un seul manque, refuser toute la comparaison. |

## Condition préalable de confidentialité

1. Reprendre [les décisions de retrait](../rebranding/finalisation/droits.md) via `app.config.withdrawn` côté site avant toute lecture, même en mémoire, et avant sérialisation. La liste privée `BRAWL_WITHDRAWN_TAGS` reste côté site. Suspendre les lectures pendant une mise à jour ou une restauration tant que les décisions ne sont pas réappliquées. Si l’état du registre est incertain, fermer l’accès.
2. Contrôler chaque membre imbriqué, y compris les anciens instantanés de club. Supprimer toute entrée retirée avant tri. Si le filtrage ou la diffusion d’un agrégat est incertain, bloquer la réponse. Vérifier également les pages publiques de destination, notamment les clubs, avant activation.
3. Le bot ne conserve aucun résultat positif réutilisable. Chaque page fait une nouvelle lecture. Une absence est mémorisée 15 secondes par serveur et requête, au plus 512 entrées. Une erreur de navigation remplace la page par un message générique sans boutons. Un profil marqué retiré par erreur dans un 200 invalide toute la réponse.
4. Le client ne peut pas découvrir qu’un backend déclare public un joueur déjà retiré. Les réponses déjà reçues, captures et retraits intervenant après le dernier contrôle ne sont pas révocables par un cache. Tester les retraits en cours de navigation et documenter le traitement des copies déjà transmises avant ouverture.
5. Tests backend attendus sur données artificielles · absence d’écriture SQLite et d’appel Supercell, accès hors réseau privé refusé, retrait avant et après lecture, contrôle des deux ordres de comparaison, clubs filtrés, saisons, changement d’heure et conformité aux huit schémas.
