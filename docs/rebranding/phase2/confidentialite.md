# Confidentialité · Projet interne et audit

**Diffusion bloquée tant que les choix ci-dessous ne sont pas validés.** L’audit porte sur le dépôt. Il ne prouve ni les réglages effectifs du serveur, ni le contenu des journaux, ni les conditions contractuelles des prestataires.

## Qui traite les données et pourquoi ?

L’identité du responsable, son contact et, le cas échéant, son délégué sont à confirmer. Les bases proposées ci-dessous sont des hypothèses à examiner au regard des traitements réels. Distinguer les informations données par les utilisateurs et celles obtenues indirectement depuis les données publiques du jeu. Adapter les [modèles d’information de la CNIL](https://www.cnil.fr/fr/rgpd-exemples-de-mentions-dinformation) à chaque parcours.

| Traitement observé | Données et finalité | Base à examiner et durée constatée |
| --- | --- | --- |
| Comptes et personnalisation | Pseudo, email lorsqu’enregistré, état de vérification, empreinte Argon2id du mot de passe, profil principal, favoris, objectifs, collections et clubs pour fournir les services demandés | Exécution du service si nécessaire. Définir la politique d’inactivité et les durées après suppression |
| Sécurité | Empreintes de session et de limitation, informations générales sur navigateur et appareil, activité, adresse IP utilisée pour les contrôles, vérifications et récupération | Intérêt légitime à documenter. Fenêtres techniques ci-dessous |
| Statistiques du jeu | Tags, pseudos, clubs, membres, adversaires, coéquipiers, compositions et résultats issus de l’API officielle, trophées et rangs. Historique individuel et bilans | Séparer service demandé et données de tiers. Évaluer nécessité, balance des intérêts, information indirecte et opposition. Durée d’archive à fixer |
| Streaming | Réglages, objectifs, tag, empreinte de jeton, mesures, sessions et événements. Diffusion de statistiques filtrées à qui possède le lien | Service demandé et prévention des abus à distinguer. Durée des historiques à préciser |
| Audience facultative | Mesure générale sur pages anonymes éligibles, selon la configuration et les préférences décrites ci-dessous | Vérifier le régime de consentement et la base applicable. Durées du prestataire inconnues |

## Cookies, sécurité et durées

- Les cookies de session ont une durée de validité de sept jours. Le cookie du formulaire de connexion et les contextes d’inscription ou de récupération durent quinze minutes. Les codes email expirent après cinq minutes. Le délai de renvoi est de soixante secondes. Les contrôles de tentatives de connexion utilisent quinze minutes et les quotas email une heure. Les cookies de compte sont HttpOnly, SameSite Lax et sécurisés en HTTPS. Les deux domaines disposent de leurs propres cookies.
- Le stockage local du catalogue conserve la préférence de présentation `brawliprout.roster.view`. Le script de mesure lit également `umami.disabled`. Ces choix peuvent être effacés depuis le navigateur.
- La fenêtre de quota Streaming couvre vingt-quatre heures. Lors d’une suppression, des intervalles et empreintes pseudonymisées du tag et, s’il est disponible, de l’email peuvent subsister pour éviter le contournement du quota. Le nettoyage observé dans `retain_usage` intervient à l’occasion du traitement. Une fenêtre de calcul ou une expiration de cookie ne garantit pas une purge physique à l’heure exacte.
- Aucun délai global de suppression des parties, des relevés, des logs, des copies de sauvegarde ou des données prestataires n’est déduit de ces constantes. Vérifier les rotations et suppressions réelles.

## Destinataires et mesure d’audience

L’application contacte côté serveur l’API Supercell et, si configuré, Resend pour les emails. Les visuels Brawlify peuvent être demandés par le navigateur, qui communique alors avec le CDN. Les bilans publics comportent un tag et une période. Une image téléchargée ou copiée par un tiers échappe au contrôle du site. L’URL OBS doit rester secrète. Sa révocation coupe les nouvelles lectures.

Umami Cloud est conditionné à un identifiant valide et aux hôtes autorisés. Le code exclut notamment les comptes connectés, le Studio, OBS, l’authentification et l’administration. Il tient compte de DNT, GPC et de l’option locale de refus. Suivi automatique du script désactivé. L’événement transmet domaine, modèle de route normalisé sans requête ni identifiant de joueur, origine précédente si disponible, titre générique, langue et dimensions d’écran. Le chargement du script distant implique aussi une connexion réseau au prestataire. Ces filtres ne démontrent aucune exemption. Vérifier la [grille de la CNIL sur les traceurs de mesure d’audience](https://cnil.fr/fr/cookies-solutions-pour-les-outils-de-mesure-daudience) avant activation. Si les conditions ne sont pas réunies, garder la mesure éteinte jusqu’à mise en conformité.

Qualifier les rôles réels d’OVHcloud, de l’opérateur des copies externes, de Supercell, de Resend, de Brawlify et d’Umami. Vérifier contrats, lieux, accès, transferts éventuels hors EEE, garanties et journaux. Ne pas traiter automatiquement tous ces acteurs comme sous-traitants.

## Droits, suppression et mineurs

Prévoir un canal vérifié pour l’accès, la rectification, l’effacement, la limitation, l’opposition et, selon les conditions applicables, la portabilité et le retrait du consentement. Expliquer le recours à la CNIL. Décrire les champs nécessaires ou facultatifs au moment de la collecte. La suppression depuis les paramètres efface le compte et ses relations privées selon le schéma. Les archives partagées du jeu et les sauvegardes ne sont pas effacées en bloc par cette action. Documenter le traitement des retraits après restauration.

Un tag ne prouve pas l’identité du joueur. Les fiches et les données de tiers restent hors index, mais les fiches publiques demeurent consultables. Prévoir une information compréhensible par les jeunes, une procédure de retrait accessible et une vérification minimale des demandes. Faire valider le régime de participation et l’intervention éventuelle des représentants légaux selon la base retenue. Voir les [recommandations de la CNIL sur les mineurs](https://www.cnil.fr/fr/les-droits-numeriques-des-mineurs).

## Éléments contrôlés dans le dépôt

`accounts.py`, `account_pages.py`, `email_verification.py`, `account_deletion.py`, `settings_pages.py`, `stream_policy.py`, `streaming.py`, `analytics.py`, `static/analytics.js`, `static/roster.js`, `game_images.py`, `resend_email.py` et les services de collecte. Les règles n’ont pas été modifiées pendant la phase 2.

## Questionnaire de validation

1. Sous quel statut le service est-il édité, et quelles identité, coordonnées professionnelles ou publiables et direction de publication faut-il indiquer ?
2. Qui est responsable des traitements et quelles adresses utiliser pour le contact public, les droits et les signalements, avec quel délégué éventuel ?
3. Quelles entités hébergent réellement le site et les sauvegardes, dans quels pays, avec quelles coordonnées et garanties contractuelles pour les autres prestataires actifs ?
4. Quelles bases et durées valider pour les comptes inactifs, les archives de tiers, les sessions de live, les journaux et les copies, et comment exécuter les retraits ?
5. Umami est-il effectivement activé, avec quelles options, durées et justification d’exemption ou quel recueil du consentement ?
6. Quelle politique appliquer aux mineurs, aux demandes des représentants légaux et aux retraits de fiches, et quels droits sont confirmés pour le nom, le domaine et le logo ?
