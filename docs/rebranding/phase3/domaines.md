# Domaine, messagerie et référencement

> Le propriétaire a depuis confirmé la boîte de contact Zimbra et ses essais. Ne pas la recréer. La validation de Resend reste distincte. Voir le [dossier de finalisation](../finalisation/README.md).

Mode opératoire manuel pour une fenêtre autorisée. Les valeurs des zones, du contrat, de Resend et du compte Google restent à vérifier par leur propriétaire. Aucun enregistrement, compte ou message n’a été créé.

## C · Zone web OVHcloud

1. Dans la console OVHcloud, ouvrir **Domaines & DNS → bstracker.fr → Vue d’ensemble**. Comparer les serveurs DNS annoncés avec les NS effectivement délégués. Si la zone est gérée ailleurs, arrêter et identifier le gestionnaire. Ouvrir **Zone DNS**, exporter la zone en texte dans un emplacement privé, noter les TTL, les redirections OVH et les services associés. Suivre le [guide de gestion de zone OVHcloud](https://github.com/ovh/ovhcloud-docs/blob/develop/docs/fr/guides/web-cloud/domains/dns-zone-edit.mdx).
2. Obtenir l’IPv4 publique directement du propriétaire et la recouper avec le VPS cible dans la console. L’ancienne résolution seule ne prouve pas l’adresse du serveur. Vérifier la desserte 80 et 443, pare-feu, NAT éventuel, éventuels CAA et absence d’autre proxy à remplacer. **Ne rien éditer dans brawliprout.fr**, même pour www. Si ces deux noms n’arrivent pas déjà sur le bon proxy, suspendre.
3. Dans la zone **bstracker.fr uniquement**, modifier l’entrée existante ou choisir **Ajouter une entrée**, sélectionner le type, saisir le sous-domaine et la cible, contrôler l’aperçu complet puis valider. Ne pas réinitialiser la zone. La racine correspond au champ sous-domaine vide.

| Nom | Type | Décision |
|---|---|---|
| racine | A | Une seule IPv4 confirmée du VPS. Remplacer uniquement le pointage web de parking identifié |
| www | CNAME | `bstracker.fr.` avec point final. Si un autre enregistrement indispensable occupe ce nom, ne pas forcer le CNAME. Employer un A identique à la racine après validation |
| racine et www | AAAA | Uniquement si IPv6 du même VPS confirmée, routée et fonctionnelle en HTTPS. Corriger ou retirer seulement une ancienne cible web incompatible identifiée après export. Aucun AAAA propre sous un CNAME |
| autres noms et services | MX, TXT, SRV, CNAME, CAA, etc. | Conserver les preuves, MX, SPF, DKIM, DMARC, autoconfiguration et services. Examiner tout conflit avant intervention |

Repérer les redirections web OVH, doublons A/AAAA et éventuels TXT de parking. Ne retirer que la redirection de parking démontrée incompatible. Aucun effacement global de TXT. Un CNAME ne cohabite pas avec les données existantes du même nom. Pendant la propagation, le nouveau nom peut ne pas encore présenter de certificat. Ne pas le promouvoir.

### Contrôles de résolution

PowerShell, avant et après. Comparer les réponses des autorités, du résolveur local et d’un second réseau après expiration des anciens TTL. Un AAAA absent peut être normal. Une erreur de résolution, un serveur divergent ou une mauvaise cible bloque la suite.

```powershell
$zones = 'bstracker.fr','brawliprout.fr'
foreach ($zone in $zones) {
    $servers = (Resolve-DnsName $zone -Type NS -DnsOnly -ErrorAction Stop |
        Where-Object Type -eq NS).NameHost
    if (-not $servers) { throw "NS introuvables pour $zone" }
    foreach ($name in $zone,"www.$zone") {
        foreach ($type in 'A','AAAA','CNAME') {
            Resolve-DnsName $name -Type $type -DnsOnly
            foreach ($ns in $servers) { Resolve-DnsName $name -Type $type -Server $ns -DnsOnly }
        }
    }
    foreach ($type in 'MX','TXT') { Resolve-DnsName $zone -Type $type -DnsOnly }
}
```

Ubuntu avec `dig` disponible, sans installation imposée.

```bash
for zone in bstracker.fr brawliprout.fr; do
  dig +short NS "$zone"
  dig +short CAA "$zone"
  for name in "$zone" "www.$zone"; do
    for t in A AAAA CNAME; do dig +noall +comments +answer "$name" "$t"; done
  done
done
```

Une fois Caddy démarré en E, il demande et renouvelle les certificats des noms configurés. Conserver ses volumes, vérifier chaîne, nom et dates selon [F](deploiement.md). Si une autorité refuse le domaine, vérifier les autorités DNS, CAA, connectivité entrante et journaux privés avant toute nouvelle tentative. Ne pas boucler sur des recréations. Voir [conditions d’HTTPS automatique](https://caddyserver.com/docs/automatic-https).

## Réception et envoi indépendants

Le dépôt confirme un client [Resend](../../../app/resend_email.py) via HTTPS, avec vérification TLS et sans suivi de redirection. `BRAWL_EMAIL_PROVIDER=resend`, `RESEND_API_KEY` et `BRAWL_EMAIL_CODE_SECRET` sont distincts. L’exemple décrit `BSTracker <noreply@mail.brawliprout.fr>`. Il ne prouve ni l’expéditeur actif, ni les domaines vérifiés, ni les permissions de la clé. Garder les valeurs en service, y compris pendant G et H.

1. **Réception**. Dans **Web Cloud → Zimbra Mail**, vérifier qu’un compte ou alias est disponible dans l’offre existante. Associer bstracker.fr, vérifier la propriété, contrôler les MX et priorités exacts du service à la racine avant de valider, puis créer ou associer `contact@bstracker.fr` dans Comptes e-mail. Refuser toute réécriture automatique non revue des MX/TXT existants. Si l’offre ne le permet pas, suspendre. Prévoir accès protégé et responsable de traitement des demandes. Ne définir `BRAWL_CONTACT_EMAIL` qu’après validation de la boîte et autorisation d’un essai de réception. [Guide Zimbra OVHcloud](https://github.com/ovh/docs/blob/develop/pages/web_cloud/email_and_collaborative_solutions/zimbra/getting_started_zimbra/guide.fr-fr.md).
2. **Envoi transactionnel**. Dans Resend → Domains, relever le domaine actif et les restrictions de clé sans copier de secret. Vérifier la capacité du forfait sans retirer le domaine historique. Proposer `mail.bstracker.fr` uniquement s’il est libre, notamment de tout CNAME de messagerie. Sinon choisir un sous-domaine libre validé. Ajouter ce domaine d’envoi, sans activer la réception Resend. Copier exactement dans OVH les noms relatifs, types, priorités et valeurs fournis pour DKIM et pour le MX de rebond et SPF du sous-domaine de retour. Ne pas doubler le suffixe. **Ne pas remplacer les MX de réception Zimbra**. Un seul SPF par nom, concilier les besoins avant de changer une politique existante. [Vérification Resend](https://resend.com/docs/dashboard/domains/introduction) et [coexistence avec une autre messagerie](https://resend.com/docs/knowledge-base/can-i-use-resend-with-an-existing-email-service).
3. **DMARC**. Inventorier `_dmarc.bstracker.fr` et la politique héritée ou spécifique à l’expéditeur. Préserver toute politique existante plus stricte. En l’absence de politique, faire valider un démarrage en observation puis un durcissement selon l’alignement réel SPF/DKIM de tous les expéditeurs. Pas d’adresse de rapports inventée. [Guide DMARC](https://resend.com/docs/dashboard/domains/dmarc).
4. **Recette différée**. Lire publiquement les entrées, cliquer sur Verify dans Resend, attendre la validation et confirmer que la clé existante est autorisée. En cas de coût, conflit ou restriction, rester sur l’expéditeur actuel. Seulement après accord distinct, tester hors production vers une boîte contrôlée, contrôler From, retour, réception, résultats SPF/DKIM/DMARC alignés et code utilisable. Ne basculer `BRAWL_EMAIL_FROM` qu’après succès et accord, indépendamment du web. Conserver l’ancien domaine vérifié pour le repli.

```powershell
Resolve-DnsName bstracker.fr -Type MX
Resolve-DnsName bstracker.fr -Type TXT
Resolve-DnsName _dmarc.bstracker.fr -Type TXT
$dkim = Read-Host 'Nom complet DKIM fourni par Resend'
$returnPath = Read-Host 'Nom complet du retour fourni par Resend'
Resolve-DnsName $dkim -Type TXT
Resolve-DnsName $returnPath -Type MX
Resolve-DnsName $returnPath -Type TXT
```

## H · Search Console

- Depuis le même compte propriétaire, inventorier les propriétés de domaine brawliprout.fr et bstracker.fr et les variantes actives. Conserver les preuves et exporter le point de départ avant G. Dans **Ajouter une propriété → Domaine**, entrer le domaine nu. Copier la valeur TXT de vérification générée par Google pour cette propriété uniquement. Pour le nouveau domaine, ajouter à la racine un TXT distinct après autorisation, vérifier sa propagation puis cliquer sur Valider. Ne jamais le committer. Pour l’ancien, réutiliser la propriété déjà vérifiée. Si un nouveau TXT est indispensable, **reporter la déclaration et demander une autorisation séparée**. Zone historique gelée. [Validation DNS Google](https://support.google.com/webmasters/answer/9008080?hl=fr).
- Quand le site final est opérationnel, valider G, puis activer le sitemap en H. Comparer les huit URL à la liste de la procédure. Soumettre `https://bstracker.fr/sitemap.xml` à la nouvelle propriété dans Sitemaps. Inspecter uniquement les huit pages publiques, vérifier canonique déclarée puis retenue, rendu, liens, métadonnées et exploration. Aucune soumission de fiche, d’overlay ou de page privée.
- Une fois le transfert public effectif et les deux propriétés validées, ouvrir **Paramètres → Changement d’adresse** sur l’ancienne propriété éligible. Choisir la nouvelle et vérifier les contrôles de Google avant confirmation manuelle. Reporter si la migration publique est partielle, l’outil indisponible ou les contrôles en échec. [Conditions de Google](https://support.google.com/webmasters/answer/9370220?hl=fr).
- Suivre les deux propriétés quotidiennement au début puis chaque semaine. Relever 404, 5xx, erreurs d’exploration, doublons, canoniques, pages indexées, sitemap, impressions et clics. Ne pas enregistrer de tags ou jetons dans ce suivi. Garder les redirections au moins un an selon le [guide de migration Google](https://developers.google.com/search/docs/crawling-indexing/site-move-with-url-changes) et maintenir l’ancien domaine et son certificat tant que les liens ou sources OBS en dépendent. Aucun délai ni classement garanti.
