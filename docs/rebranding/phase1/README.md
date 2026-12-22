# BSTracker · Rebranding et préparation SEO, phase 1

La branche locale `feature/rebranding-seo` part de `origin/dev` à `992f9f153b893b3c16731a638fcc6d35c7b5dbfe`. L’arbre initial était propre. Cette base inclut Streaming V1 via la PR 61. La production n’a pas été consultée ni modifiée.

[Identité et ressources](identite.md) · [Inventaire historique](inventaire.md) · [Validation](validation.md)

## Changements visibles

Le nom et le slogan accompagnent le trophée du kit. La navigation UX V2 et le gabarit historique réutilisent [le même composant](../../../app/templates/wordmark.html). Le changement couvre l’accueil, les profils et le tableau de bord, les favoris, les objectifs, trophées et prestige, le Classé, les brawlers et skins, les cartes, modes, clubs, les espaces de compte et d’administration et les erreurs HTML. Les erreurs techniques JSON gardent leur contrat. Le guide OBS, le Studio et le pilotage conservent leurs contrôles d’accès.

| Écran | Référence | Proposition |
| --- | --- | --- |
| Accueil, 1 280 px | [Avant](accueil-avant.png) | [Après](accueil-apres.png) |
| Connexion, 390 px | [Avant](connexion-avant.png) | [Après](connexion-apres.png) |

[Carte Trophées téléchargée](bilan.png) · [Overlay mixte en aperçu local](overlay.png). Données d’essai, ressources distantes bloquées ou simulées.

Les trois bilans réutilisent le même canevas pour l’aperçu et le téléchargement. Le nom de fichier devient `bstracker-{type}-{tag}-{date}.png`. Le partage natif ajoute un titre et un texte. La copie garde une URL publique relative à l’origine courante, construite avec le tag, le type et la semaine. Le repli texte BS garde le PNG exportable sans le logo. Aucune modification du calcul des indicateurs.

## Réglages et bascule future

[app/brand.py](../../../app/brand.py) définit la marque et lit l’environnement du processus au démarrage. [Compose](../../../compose.yaml) transmet au conteneur applicatif le nom d’hôte déjà utilisé pour la production et le contact facultatif. En lancement direct, exporter les variables dans le processus avant Uvicorn. Un redémarrage de l’application est nécessaire après changement. Aucun paramètre de déploiement n’a été changé sur un serveur.

| BRAWL_HOSTNAME | Canonique et image sociale absolue | Signature des visuels | Lien générique des emails |
| --- | --- | --- | --- |
| Vide, inconnu ou URL au lieu d’un hôte | Absentes | bstracker.fr pour la prévisualisation | https://brawliprout.fr |
| brawliprout.fr | Ancien domaine | BSTracker · brawliprout.fr | https://brawliprout.fr |
| bstracker.fr | Nouveau domaine | bstracker.fr | https://bstracker.fr |

L’URL absolue ne dépend ni de Host ni des en-têtes transférés. En local, pour vérifier la future configuration sans toucher au proxy, utiliser `$env:BRAWL_HOSTNAME = "bstracker.fr"` uniquement dans une session de test directe avec des données isolées. Conserver le nom d’hôte réel du site actuel en production. Ne pas modifier ce réglage sur le VPS avant d’avoir préparé le service simultané des deux origines. Il sert également à Caddy.

`BRAWL_CONTACT_EMAIL` est une adresse **publique** facultative. Une valeur absente ou invalide masque le lien. Le contact ne reprend aucune donnée de compte ni l’adresse technique d’envoi. Le dépôt ne contenait pas de pages autonomes de mentions légales ou de politique de confidentialité. Le pied de page existant a été renforcé. Faire confirmer les informations de l’éditeur, le contact, les traitements, sous-traitants, durées et droits avant de compléter ces documents. Le [point sur la Fan Content Policy et le crâne](identite.md#décision-de-publication) reste ouvert.

### Comptes et messagerie

Les utilisateurs conservent leur compte dans la même base. Les noms de cookies, durées, HMAC, protections CSRF, drapeaux HttpOnly, SameSite et Secure et préfixes HTTPS restent inchangés. Aucun attribut Domain partagé. Une nouvelle connexion peut être nécessaire sur le nouveau domaine. Une redirection après authentification utilise un chemin interne et éventuellement un tag validé. Aucune autorisation inter-origines ajoutée.

Les vérifications, renvois et récupérations utilisent des codes à six chiffres, sans lien d’authentification dans l’email. Le lien du pied d’email mène à l’accueil. Les codes gardent leur expiration et leur contexte de navigateur. Terminer sur l’hôte de départ une démarche déjà engagée. Les messages HTML et texte couvrent également changement de mot de passe, adresse et suppression. L’adaptateur conserve l’adresse de `BRAWL_EMAIL_FROM` et tout nom personnalisé, et remplace l’ancien nom de marque ou un nom absent. Aucun secret changé ni email réel envoyé.

Avant de changer d’adresse, faire vérifier le domaine émetteur et ses enregistrements SPF et DKIM selon les [instructions Resend](https://resend.com/docs/dashboard/domains/introduction). Vérifier l’alignement du From et étudier les rapports avant de renforcer progressivement [DMARC](https://resend.com/docs/dashboard/domains/dmarc). Tester réception, renvoi, récupération et notifications sur boîte contrôlée. Garder l’adresse déjà validée jusque-là.

### Streaming et continuité

Le navigateur OBS charge `/overlay#…` puis lit `/overlay/state` sur la **même origine**. Le fragment ne traverse pas HTTP. Le script envoie le Bearer uniquement à cet endpoint, sans cookies et avec refus des redirections. Conserver l’ancien hôte, son certificat, la page, les ressources statiques et le point de lecture sur le même service avec la même base. L’ancien domaine ne doit pas devenir un simple alias redirigé. Vérifier les deux flux et la révocation avant toute redirection SEO, y compris les refus d’accès. Les scripts et styles du site doivent provenir de la même révision que les gabarits.

Pas de régénération, ouverture publique, changement des objectifs, des historiques, du moteur, des quotas ou de la fréquence de collecte. La restauration en quarantaine reste une procédure distincte qui invalide les accès comme auparavant. Aucun changement de tables, volumes, sauvegardes, services systemd, dépôt, DNS ou configuration Caddy. Aucun appel Supercell ajouté. Pour revenir en arrière avant migration de domaine, rétablir ensemble code, ressources et configuration applicative précédents sur la même base. Aucun retour de schéma nécessaire pour cette phase.

## Périmètre SEO et suite

Seules les réponses GET anonymes réussies de `/`, `/clubs` et `/recaps` sans paramètres sont candidates à l’indexation. Ces pages ont une description et des métadonnées Open Graph générales. La canonique, l’image et la grande carte de partage nécessitent un domaine de confiance configuré. Les autres pages et requêtes paramétrées reçoivent `X-Robots-Tag: noindex, nofollow`, y compris administration, compte, erreurs, recherche, tags, Studio, sources et endpoints. Les fichiers statiques sans requête restent accessibles. L’authentification et les permissions demeurent nécessaires. Aucune publication de sitemap, aucune redirection générale. Le titre Umami change, son filtrage et les domaines autorisés restent en place.

Pour la phase 2, après validation de la marque, départager les pages réellement utiles aux moteurs et les fiches liées à des joueurs. Vérifier chaque canonique, les aperçus et les exclusions sur un environnement de recette. Préparer la liste des redirections publiques avec exceptions OBS, comptes et ressources, puis la mesure des deux origines et la vérification des certificats. Générer un sitemap uniquement après confirmation du domaine actif et des pages publiques. Aucune de ces opérations réseau n’a été engagée.
