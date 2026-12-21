# Accès, quotas et ordonnanceur

## Autorisations

| Mode | Utilisateur standard | Administrateur |
| --- | --- | --- |
| Désactivé | Aucun live | Pilotage uniquement |
| Administrateurs, valeur initiale | Présentation du Studio | Profils déjà suivis |
| Bêta sur invitation | Compte autorisé, adresse vérifiée et profil principal | Profils déjà suivis |
| Comptes vérifiés | Adresse vérifiée et profil principal | Profils déjà suivis |

La suspension du Studio prime sur les autres conditions. Un administrateur conserve son accès au pilotage administratif. Les comptes standards utilisent uniquement leur profil principal, qui figure dans les tags collectés par le suivi normal. Un administrateur peut également choisir un tag suivi via un autre profil principal ou le tag historique configuré. L’association d’un tag ne valide pas la propriété d’un compte Supercell.

`/streaming` propose un guide gratuit aux visiteurs et un message adapté à l’éligibilité. La navigation UX V2 reprend cette destination dans le menu mobile. `/admin/streaming` conserve le parcours administrateur des phases précédentes. Les formulaires du Studio et du pilotage vérifient l’authentification, le CSRF et les droits en transaction. Les commandes de session vérifient également le tag et la génération. Seul l’identifiant du compte connecté détermine quelles configurations et quels bilans sont lisibles. Le pilotage affiche des informations opérationnelles sans renvoyer les URL ni les historiques individuels.

Un changement de profil principal révoque le lien et clôture le live dans la même écriture. Une suspension, une perte d’accès par changement de mode ou un retrait de la bêta lorsque celle-ci est nécessaire produisent le même effet. Le moteur recontrôle les droits pendant les lives. Après rétablissement du droit, l’utilisateur doit émettre un nouveau lien si l’ancien a été révoqué.

## Calcul du quota

Pour chaque identité, prendre chaque segment et calculer la longueur de son intersection avec les dernières 86 400 secondes. Sa fin est la clôture enregistrée, ou le minimum de l’heure courante et de l’échéance pour un live actif. Additionner les durées indépendamment pour le compte et pour le tag. La consommation contraignante est la plus élevée des deux. Les mêmes minutes ne sont donc pas déduites deux fois.

Le solde positif limite la durée demandée dès la réservation. Une session de quatre heures peut démarrer avec 23 minutes si c’est tout le temps disponible. Une prolongation exige une heure entière disponible au-delà de l’échéance, sans dépasser huit heures depuis le départ. Une réinitialisation clôture puis réserve sous la même transaction. Si la réservation échoue, l’ancienne session reste en place. Le temps consommé est conservé après une interruption, une réinitialisation ou un changement de présentation.

Exemple avec une limite de huit heures, six heures sur le compte et sept sur le tag. Une nouvelle session peut durer au plus une heure. Le premier instant estimé de libération est calculé d’après la sortie des secondes les plus anciennes de la fenêtre pour chaque contrainte déterminante. L’estimation évolue si le live continue. Aucune réinitialisation à minuit.

Après suppression, les préférences et bilans disparaissent par cascade. Pour chaque intervalle encore utile, une empreinte salée du tag et, si disponible, une empreinte distincte de l’adresse vérifiée normalisée sont conservées sur des lignes sans identifiant de compte. Les préfixes séparent les deux usages. Les horaires peuvent permettre un rapprochement et le sel est conservé dans la même base. Ces traces restent pseudonymisées et doivent être protégées comme le reste de la sauvegarde. Le calcul ignore immédiatement tout intervalle sorti de la fenêtre. La purge physique est programmée au démarrage puis environ chaque minute et lors des suppressions. Les sauvegardes déjà créées suivent leur propre rétention.

Le contrôle limite les recréations réutilisant le tag ou la même adresse vérifiée. Un changement simultané d’adresse et de tag après suppression ne peut pas être corrélé sans un autre identifiant. Aucune empreinte de navigateur ou d’appareil n’est introduite.

## Débit et équité

Un ordonnanceur par processus maintient pour chaque tag une génération, une échéance, une date de fin et une erreur éventuelle. Il examine les échéances les plus anciennes d’abord et espace les départs planifiés d’au moins une seconde. Hors session il se réveille pour les commandes et la purge. Avec un live actif il contrôle les réservations toutes les cinq secondes au plus tard, plus tôt si nécessaire.

| Protection interne | Choix |
| --- | --- |
| Collectes de joueurs en parallèle | Quatre tâches réseau au maximum, chacune pouvant regrouper profil et journal |
| Départs accélérés | Deux places simultanées pour les tags en live, priorité laissée au suivi normal |
| Espacement réseau pendant les lives | Au moins 200 ms entre départs de paires, y compris les actualisations |
| Relevé Streaming | 60, 90 ou 120 s après traitement, selon le réglage |
| Cycle normal | Intervalle existant, 900 s par défaut |
| Demande manuelle standard sur un tag en live | Tâche en cours partagée, sinon résultat récent réutilisé avant 60 s |
| Actualisation du Studio administrateur | Garde de 5 s déjà présente, mêmes limites de réservation, de quota, de concurrence et de suspension |
| Erreur 429 | Suspension partagée du collecteur de joueurs, délai explicite respecté ou attente croissante bornée à 900 s, sans rafale de rattrapage |

Il s’agit de limites internes de protection du service. Aucun quota officiel Supercell n’est supposé. Les autres routes de profil passent par `collect` ou `collect_recent` et rejoignent la même réservation. Les appels provenant du service des clubs restent distincts. Un arrêt ne supprime pas une tâche déjà engagée pour d’autres parcours. La génération est vérifiée à la livraison avant toute modification du bilan.

## Paramètres et intervention

L’écran `/admin/streaming/pilotage` présente un instantané actualisable. Les mesures API correspondent aux tranches horaires en mémoire du processus. Les appels sont imputés à l’origine ayant lancé la tâche. La projection à pleine capacité suppose deux appels par relevé sans erreur ni actualisation supplémentaire.

Une réduction de capacité laisse les lives existants aller à leur terme et interdit les nouveaux départs excédentaires. Le changement de cadence ajuste les prochaines échéances. Une baisse du quota peut avancer la clôture ou terminer un live ayant épuisé sa nouvelle limite. Une hausse ne prolonge pas d’office un live. L’arrêt forcé vise une session et sa génération. L’arrêt d’urgence désactive le Studio, termine les lives et invalide les liens sans arrêter le suivi normal.

## Sources navigateur

La source récupère uniquement les valeurs nécessaires au modèle et les événements de la génération publique. Le secret de 256 bits reste dans le fragment et l’en-tête Bearer. Seule l’empreinte est enregistrée. Les routes sont exclues des analytics et les réponses sont non stockables. Les nouvelles lectures vérifient les permissions même sans cookie. La révocation rend le lien inutilisable.

Les lectures de l’état sont comptées en mémoire par minute fixe. Limites initiales de 30 échecs par adresse cliente, 2 400 lectures par adresse et 12 000 par processus. Au-delà, le service répond 429 et le lecteur conserve temporairement son dernier rendu. Les compteurs ne contiennent aucun jeton. Confirmer en phase 4 la visibilité correcte des adresses clientes derrière le proxy afin de limiter les effets sur les réseaux partagés.
