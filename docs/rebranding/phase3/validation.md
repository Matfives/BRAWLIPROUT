# Décisions avant publication

> Le [dossier de finalisation](../finalisation/README.md) actualise les décisions de phase 3, la conservation et le schéma SQLite. Les contrats et durées restent à vérifier avant publication des pages juridiques. Les copies sur ordinateur sont à contrôler indépendamment de toute solution S3.

## Six réponses à valider en privé

Le service proposé est BSTracker sur bstracker.fr, service communautaire gratuit de statistiques Brawl Stars. La première réponse suggère une personne physique éditrice non professionnelle, également responsable de publication. Les informations nominatives proposées sont tenues hors du dépôt en attendant l’accord de publication. Cette proposition ne tranche ni le statut ni les mentions requises.

1. **Éditeur** — Confirmes-tu le statut non professionnel, l’identité et le responsable proposés, ainsi que les coordonnées que tu autorises à publier ?
2. **Droits et contact** — Qui est responsable des traitements et quelles adresses utiliser pour le public, les demandes de droits, les signalements et un éventuel délégué ?
3. **Hébergement et prestataires** — Quelles entités, coordonnées, localisations et garanties contractuelles sont confirmées pour le VPS, les copies externes, la messagerie et les autres prestataires ?
4. **Données** — Quelles bases, durées et procédures de retrait appliquer aux comptes inactifs, données de tiers, historiques de live, journaux et sauvegardes, y compris après reprise ?
5. **Audience** — Umami est-il actif, avec quels réglages, quelles durées et quel dispositif de consentement ou justification d’exemption ?
6. **Mineurs et identité graphique** — Comment traiter les demandes des mineurs et représentants, le retrait de fiches et quels droits sont confirmés pour le nom, le domaine et le logo ?

## Intégration préparée

Après réponses et validation des textes, reprendre les [mentions légales](../phase2/mentions-legales.md) et la [confidentialité](../phase2/confidentialite.md). Vérifier sur pièces le contrat d’hébergement, les prestataires et les pratiques réelles. Distinguer identité de l’éditeur, responsable du traitement, contact public fonctionnel et adresse technique d’envoi. Conserver une notice de non-affiliation. Examiner particulièrement le crâne dans l’étoile, le nom et le domaine au regard de la [Fan Content Policy de Supercell](https://supercell.com/en/fan-content-policy/). La validation graphique ne vaut pas autorisation juridique.

Prévoir ensuite deux gabarits Jinja publics `/mentions-legales` et `/confidentialite`, liens dans les pieds de page publics et au moment de la collecte, sans modifier la source OBS. Ne pas élargir automatiquement les huit URL du sitemap. Vérifier accessibilité mobile, contacts réels, droits et retrait, information des jeunes, conformité des réglages d’audience, absence de champs provisoires et d’appels au jeu. Aucune page incomplète exposée dans cette phase.

## Checklist de décision

- [ ] **A** · Révision exacte revue, textes et droits validés, risques de migration acceptés.
- [ ] **B** · Deux revues distinctes, CI Linux, Docker, HTTPS et reprise réussie, SHA final consigné.
- [ ] **C** · IPv4 confirmée, IPv6 vérifiée ou absente, quatre noms résolus, aucune édition de la zone historique ni régression mail.
- [ ] **D** · Montage et image de repli identifiés, aucun live, lot horodaté intègre et chiffré, copie distante contrôlée.
- [ ] **E** · Un worker, un collecteur, même volume, quatre hôtes, anciens paramètres de sécurité et quotas, aucune 301 de migration.
- [ ] **F** · TLS et OBS existant validés par le titulaire, reconnexion, historique et cycle normal retrouvés, aucune donnée privée dans les journaux.
- [ ] **G** · 301 HTTPS en une étape pour les liens admis, protections inchangées, huit canoniques finales, sitemap encore coupé.
- [ ] **H** · Huit entrées uniquement, robots correct, propriétés validées, soumission et changement d’adresse si éligible.
- [ ] **I** · Seconde copie vérifiée, supervision et repli possibles. Garder les références privées des vérifications.
