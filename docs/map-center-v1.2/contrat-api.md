# Contrat Supercell

Le 29 décembre 2026, deux requêtes anonymes vers l’hôte officiel ont renvoyé **HTTP 403** pour `GET /v1/events/rotation` et `GET /v1/swagger.json`. Le portail public renvoie vers sa documentation interactive. Aucun jeton ni secret de production n’a été utilisé. L’observation anonyme ne confirme aucun champ de succès. [Portail développeur Brawl Stars](https://developer.brawlstars.com/#/documentation)

| Sujet | Hypothèse V1.2 validée sur fixtures | À confirmer sur une source officielle |
| --- | --- | --- |
| Réponse | Tableau JSON de 1 à 128 objets et au plus 256 Kio. `event` est un objet. | Racine, valeurs nulles, liste vide légitime, cas d’erreur et taille typique. |
| Horaires | `startTime` et `endTime` requis, fuseau explicite, début strictement antérieur à la fin. Normalisation UTC. | Format documenté et cas de bornes manquantes. |
| Identité | `event.mode` et `event.map` requis dans le modèle. `event.id` et `slotId` facultatifs. `slotId` identifie une occurrence à un emplacement et ne sert pas d’ID de carte. | Champs garantis, stabilité des IDs, réutilisation, portée des IDs et éventuel ID numérique de mode. |
| Actuel et futur | Séparation selon les bornes reçues. Aucun événement futur extrapolé. | Présence effective de rangées futures et horizon sur plusieurs bascules. |
| Événements spéciaux | Une entrée présentable au format attendu conserve son mode brut. | Couverture des modes temporaires et variantes sans identifiant ou sans carte. |
| Classé | Section distincte indisponible. | Source officielle datée, répétable et explicitement liée à la saison et à son pool. |
| Quotas | Plancher local de 900 s entre rotations, respect du délai reçu si disponible. | Quota officiel par IP, jeton ou projet, limites en rafale, règles de diffusion et budget cumulé. |

La référence secondaire décrit une liste d’événements actuels avec début, fin, emplacement et objet événement. Elle ne constitue pas un contrat de service. [Référence BrawlStats EventRotation](https://brawlstats.readthedocs.io/en/latest/api.html#brawlstats.models.EventRotation)

Avant toute alimentation réelle, lire les conditions API dans le portail connecté et vérifier la diffusion publique des horaires et assets, notamment des annonces futures. Les conditions générales et la politique de fan content restent applicables. [Conditions de Supercell](https://supercell.com/en/terms-of-service/) · [Fan Content Policy](https://supercell.com/en/fan-content-policy/)

## Vérification par Mathis

1. Dans le portail développeur, lire le Swagger authentifié et créer une clé dédiée à un essai depuis une IP de sortie autorisée. Conserver la clé localement.
2. Sur un poste isolé du VPS, installer `requirements.txt`, définir `PYTHONPATH=.` et lancer `python docs/map-center-v1.2/probe.py` dans un terminal interactif. Saisir la clé au prompt masqué. La sonde fait une seule requête, désactive les redirections et proxies d’environnement et ne modifie aucun cache.
3. Noter la date, le statut HTTP, les comptes de champs, la compatibilité et le dernier début et la dernière fin observés. Refaire une observation à des moments distincts autorisés, dont un changement de journée et un événement spécial connu si disponible. Comparer les modes et emplacements à l’interface du jeu et aux garanties écrites. Ne pas provoquer volontairement un HTTP 429.
4. Transmettre uniquement des conclusions et des exemples expurgés autorisés. Garder la clé hors du chat, de l’historique de commandes, des traces, des captures et de GitHub. Révoquer la clé de test après qualification.
5. Faire valider séparément le contrat, le budget partagé avec profils, journaux, clubs et streaming, et les conditions de publication avant d’envisager l’activation.
