# Textes préparés et conditions de publication

La source unique des deux textes est le [gabarit public](../../../app/templates/legal.html). La [configuration](../../../app/legal.py) autorise les GET et HEAD anonymes sur `/mentions-legales` et `/confidentialite`, avec liens dans le pied de page et information à l’inscription. Pas d’analytics, pas de sitemap, réponses sans stockage et hors index. Aucun lien ajouté à la source OBS.

**Publication suspendue sur décision du propriétaire.** Avec `BRAWL_LEGAL_APPROVED=0` ou l’un des trois textes manquants, les liens sont absents et les routes répondent 404. La version actuelle suppose Umami coupé. Le mode d’audience actif rend ces textes indisponibles pour éviter une affirmation erronée. Avant toute future réactivation, revoir préalablement cette règle et les textes.

Dans une recette isolée, après contrôle des pièces, préparer uniquement des chaînes publiques sans HTML, chacune sur une ligne. Jinja échappe les valeurs. Le contrôle automatique de présence ne valide pas leur exactitude.

| Variable | Contenu à valider avant de passer le drapeau à 1 |
|---|---|
| `BRAWL_LEGAL_HOST` | Entité contractante OVHcloud, adresse exacte, téléphone si applicable et identification des autres prestataires de stockage requise selon le régime retenu |
| `BRAWL_LEGAL_TRANSFERS` | Destinataires et pays effectivement vérifiés, mécanisme applicable à chaque flux hors EEE, accès aux garanties et moyen d’en obtenir copie |
| `BRAWL_LEGAL_LIMITS` | Durées ou critères effectifs selon les traitements, écarts entre simulation et effacement, sauvegardes y compris ordinateur, demandes de retrait, logs et données prestataires |

Vérifier sur les quatre origines les textes, les liens, l’absence de données privées et les paramètres applicatifs après recréation de l’application. Maintenir `BRAWL_UMAMI_ENABLED=0`. Configurer séparément `BRAWL_CONTACT_EMAIL=contact@bstracker.fr`. Ne jamais coller les contrats ou coordonnées personnelles non destinées à être publiées dans ces variables.

## Identification et mineurs

Hypothèse à confirmer avec le propriétaire et un conseil selon le lieu d’établissement, le public visé et l’activité réelle. En droit français, l’[article 1-1 de la LCEN](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000049568614/2026-04-25) distingue le régime général du régime non professionnel permettant, sous conditions, de limiter l’identification publique à celle de l’hébergeur et à son adresse si les éléments d’identité requis lui ont été fournis. Vérifier ce dépôt, l’applicabilité de cette option quand le nom apparaît ailleurs et les autres mentions de stockage. À défaut, revoir les mentions générales, dont domicile et téléphone pour la personne physique, avant toute ouverture. Aucun domicile ou numéro supposé.

Les articles 12 à 14 du [RGPD](https://eur-lex.europa.eu/eli/reg/2016/679/oj/fra) prévoient séparément l’identité et les coordonnées du responsable des traitements. Le texte préparé donne le nom confirmé et une adresse fonctionnelle. Cela ne garantit ni anonymat ni suffisance dans tous les cas. Vérifier le besoin de désigner un DPO (art. 37), la nécessité d’une analyse d’impact (art. 35, suivi, échelle et mineurs) et documenter les responsabilités. Gratuité et caractère personnel ne dispensent pas à eux seuls un service public de ces vérifications.

Le seuil de 15 ans est une règle produit. Le consentement à certains traitements en ligne et la capacité de conclure un contrat sont distincts. L’inscription est bloquée avant l’envoi initial et avant la création sans déclaration positive, sans date de naissance ni justificatif systématique. L’âge reste déclaratif. Les anciens comptes reçoivent une information dans les paramètres, sans suppression. Pour les 15–17 ans, vérifier la nature courante de l’acte, la maturité, la clarté des informations, les risques de diffusion et le recours des parents. Voir les [conditions de la CNIL](https://www.cnil.fr/fr/recommandation-1-encadrer-la-capacite-dagir-des-mineurs-en-ligne) et la [règle du consentement des mineurs](https://www.cnil.fr/fr/recommandation-4-rechercher-le-consentement-dun-parent-pour-les-mineurs-de-moins-de-15-ans). Consultation publique sans compte, sans publicité personnalisée ni profilage publicitaire.

## Registre de travail

Bases envisagées selon l’article 6. Les soumettre à validation avant ouverture. Ne pas assimiler la case d’âge à un consentement global.

| Finalité et provenance | Base proposée | Vérification |
|---|---|---|
| Pseudo, empreinte du mot de passe, email, codes, profil choisi, préférences, favoris, clubs | Exécution du service demandé pour les données indispensables | Distinguer vérification, sécurisation et options. Expliquer les champs obligatoires |
| Statistiques demandées et Studio, objectifs, configuration, événements et diffusion volontaire | Exécution du service demandé | Distinguer les tiers et rappeler la portée du lien OBS |
| Profils, membres, adversaires et coéquipiers obtenus de Supercell, archives automatiques, trophées, prestige, Classé | Intérêt légitime à proposer des historiques et statistiques partagés | Formaliser nécessité, attentes, alternatives, balance des intérêts et opposition, surtout pour les mineurs. Un tag public peut identifier une personne |
| Protection de compte, IP, appareils, anti-abus, quotas, sauvegardes et journalisation | Intérêt légitime de sécurité, obligation légale uniquement si le texte applicable est identifié | Minimiser, cloisonner et justifier chaque durée |
| Demandes de droits et preuve de traitement | Obligations RGPD et nécessité documentée d’éviter les réapparitions | Limiter le registre, les accès et la durée de preuve |

Information indirecte des tiers (art. 14) à organiser dans le délai applicable, au plus tard dans le mois ou dès la première communication ou transmission si antérieure. Le pied de page seul ne démontre pas son respect. Évaluer et documenter toute exception et ses garanties. Les cookies de session, formulaire et vérification sont limités à leurs fonctions. Vérifier aussi la préférence locale du catalogue et les requêtes vers les images. Distinguer nécessité fonctionnelle et mesure d’audience.

## Prestataires et pays

Le serveur de Beauharnois est confirmé. La [liste de la Commission](https://commission.europa.eu/law/law-topic/data-protection/international-dimension-data-protection/adequacy-decisions_en) limite l’adéquation canadienne aux organisations commerciales couvertes. Vérifier le destinataire, le champ de la loi canadienne applicable et les transferts ultérieurs. Ni la seule région BHS ni la marque OVHcloud ne suffisent.

Inventorier OVHcloud et sa chaîne de support, Zimbra, Resend, Supercell, Brawlify et les anciennes données Umami. Pour chaque acteur, établir rôle, contrat et sous-traitants, accès distants, lieux de traitement et rétention. Vérifier les accords de traitement requis et l’instrument de transfert effectif. À défaut d’adéquation applicable, examiner les garanties de l’article 46, clauses types, analyse d’impact du transfert et mesures complémentaires. Suspendre les flux dépourvus de garantie valable. Voir le [guide CNIL sur les transferts](https://www.cnil.fr/fr/responsables-de-traitement-comment-identifier-et-traiter-des-transferts-de-donnees-hors-ue). Le [DPA publié par Resend](https://resend.com/legal/dpa) ne prouve pas les clauses effectivement acceptées pour ce compte.

## Identité graphique

Nom, domaine, logo et mention d’indépendance conservés. La [politique Supercell](https://supercell.com/en/fan-content-policy/) limite notamment la modification des ressources, les signes ressemblant aux marques et leur usage dans les domaines. Vérifier la provenance du crâne dans l’étoile, les licences des visuels et la portée du sigle BS. En cas de doute, obtenir une autorisation ou faire approuver une alternative avant diffusion. Aucune recherche préliminaire, gratuité ou mention de non-affiliation ne vaut autorisation.
