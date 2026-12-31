# Première observation authentifiée et contrat local

Mathis a effectué un appel dédié depuis son ordinateur. Le relevé agrégé transmis pour GET /v1/events/rotation indique HTTP 200 le **2026-12-30T14:14:31.432796+00:00**. Aucun appel de vérification supplémentaire.

| Mesure | Résultat |
| --- | --- |
| Entrées | 14 |
| Présences à la racine des entrées | startTime 14, endTime 14, slotId 14, event 14 |
| Présences dans event | id 14, mode 14, map 14, modeId 14 |
| État à l’observation | 14 actives, aucune future, aucune expirée |
| Début maximal | 2026-12-30T14:00:00+00:00 |
| Fin maximale | 2027-01-05T08:00:00+00:00 |
| Normalisation V1.2 | Compatible sur cet échantillon |

La fin maximale borne un événement déjà actif. Elle ne renseigne ni sur son successeur ni sur un horizon de prévision. La [sonde](../map-center-v1.2/probe.py) compte les clés présentes, même nulles. La réponse brute est absente. Aucune valeur d’identifiant, de mode, de nom, de type de modeId ou d’ordre de passage ne peut en être déduite. Ne pas produire quatorze lignes d’historique à partir du résumé.

## Choix de BSTracker

Le [contrat précédent](../map-center-v1.2/contrat-api.md) documente les essais anonymes. Le [portail officiel](https://developer.brawlstars.com/#/documentation) reste à confronter à ce relevé depuis une session autorisée. Les règles suivantes sont des garde-fous locaux. Le caractère obligatoire des champs API, leur nullabilité, la stabilité des identifiants, les quotas et la couverture des événements spéciaux restent à vérifier.

- Tableau de 1 à 128 entrées, corps de 256 Kio au maximum. Horaires avec fuseau, normalisés UTC, début strictement antérieur à la fin. Actif si début ≤ maintenant < fin. Un début ultérieur reçu permet seul une annonce future.
- Mode alphanumérique ou souligné, carte imprimable non vide. event.id facultatif strictement positif, slotId facultatif non négatif, tous deux sous 2³¹. Conserver un mode inconnu valide. En cas de lot rejeté, maintenir l’instantané précédent et signaler son ancienneté.
- Retenir event.modeId comme métadonnée facultative si entier dans [0, 2³¹[, booléens exclus. Ignorer une valeur inconnue pour préserver les anciennes lectures. Aucun usage pour déduire le mode ou la carte. Les instantanés V1.1 sans cette clé restent lisibles. Son ajout ne change ni les URL par mode et ID, ni l’empreinte de repli sans ID.
- Les visiteurs lisent uniquement le cache local. Les horaires s’affichent dans le fuseau du navigateur avec repli UTC. Les comptes à rebours se basent sur l’heure du serveur. L’absence de future entrée, la péremption, l’échec de lecture et le filtre vide ont des messages distincts.

## Budget et limitations

Alimentation automatique désactivée par défaut. À 900 s, le maximum théorique régulier ajouté est de 4 appels par heure, 96 par jour et 2 880 en 30 jours. Ce calcul exclut les autres usages et ne constitue pas un quota officiel. L’historique n’ajoute aucun appel.

L’automate sert d’abord les joueurs et saute les rotations si une collecte ou un club est occupé. Il conserve la réservation de 900 s avant transport et le verrou de fichier libéré par le noyau. Un HTTP 429 sur l’une des routes partage une échéance locale entre profils, journaux, streaming, clubs et rotations. Retry-After accepte secondes et date HTTP. À défaut de valeur positive, attendre 60 s pour clubs et rotations, et appliquer le recul progressif existant pour les joueurs. La réservation du cache peut être plus longue que la pause partagée.

Le fichier voisin *.rotations.api.pause contient uniquement l’échéance Unix maximale. Verrou distinct, synchronisation du fichier et remplacement atomique. Une échéance illisible suspend les appels tant que l’erreur persiste. En cas d’échec d’écriture, le processus conserve le délai en mémoire et journalise un avertissement générique. Après perte du disque ou arrêt entre réponse et écriture, la nouvelle échéance peut manquer. Les appels déjà partis ne peuvent être rappelés. Cette coordination suppose un volume commun local et une horloge système correcte. Elle ne coordonne pas des hôtes indépendants.
