# BSTracker · Dossier de revue avant lancement

Branche `feature/rebranding-seo`, base `f713cbb`, code finalisé dans `9a23178`. Les sept commits des trois phases sont conservés. Le travail de finalisation ajoute les protections de confidentialité, deux tables approuvées, une simulation de conservation et les contrôles de reprise. La correction manuelle dans `PasswordResetVerification.confirm` reste en place. Le même instant sert à vérifier le code et à enregistrer l’activité après une réinitialisation réussie.

**Décision du propriétaire** · Garder les pages légales hors ligne tant que les contrats et durées ne sont pas vérifiés. Aucune intervention sur le VPS, ses DNS, son stockage, les boîtes email ou GitHub. Ce dossier ne certifie pas la conformité.

## Après les PR 63 et 64

La release de référence est `70d686b`. Le [registre actualisé](exploitation.md) et la [bascule en trois étapes](mise-en-service.md) priment sur les hypothèses historiques de ce dossier.

## Lecture avant revue

- [Textes, bases proposées, contrats et points bloquants](juridique.md)
- [Conservation, migration, sauvegardes et retour arrière](conservation.md)
- [Traitement des demandes de droits et prévention des réapparitions](droits.md)
- [Umami, vérifications et arrêt manuel éventuel](umami.md)
- [Recette et limites du poste](tests.md)
- [Procédure progressive A à I actualisée](../phase3/deploiement.md)

## Décisions et périmètre

Projet personnel communautaire gratuit, sans revenu actuellement, porté par une personne physique qui se déclare éditrice non professionnelle, responsable de publication et des traitements. Aucun DPO désigné. Adresse publique `contact@bstracker.fr` sur Zimbra Starter, réception et envoi vérifiés par le propriétaire. Cela ne valide pas un domaine Resend. Conserver l’expéditeur transactionnel actuel.

Le propriétaire confirme OVHcloud, Beauharnois (BHS, Québec, Canada), Ubuntu 24.04, 2 vCores, 4 Go de mémoire et 40 Go de disque. Conserver le serveur. Recouper en privé l’IPv4 fournie avant modification DNS. Pas d’adresse réseau ni de coordonnées privées à recopier dans le site. Les copies déclarées se trouvent sur le VPS et, chiffrées, sur l’ordinateur du propriétaire. S3 reste une possibilité technique testée en simulation. Son utilisation réelle n’est pas établie.

## Checklist de passage

- [ ] Revoir le diff et les fichiers suivis, fixer le SHA et obtenir l’accord distinct de publication. CI et revue vers dev puis nouvelle revue et CI vers main.
- [ ] Obtenir les pièces manquantes du dossier juridique. Vérifier les droits graphiques, les contrats, les durées, le traitement des mineurs et les transferts. Relire le rendu final sans données fictives. Ne pas ouvrir le nouveau site avec des mentions absentes ou inexactes.
- [ ] Vérifier Umami coupé et préserver ses éventuelles données. Reprendre le registre privé des oppositions, même en cas de restauration.
- [ ] Vérifier le volume, la capacité disque, l’absence de live et le dernier cycle. Valider un lot avant intervention, sa copie chiffrée sur ordinateur et une reprise isolée. Mettre à niveau les deux validateurs avant le premier démarrage.
- [ ] Commencer en simulation seule. Vérifier les quatre origines sur la même application, un worker, un collecteur et le même volume. Contrôler comptes, reconnexion, historique et ancienne source OBS avec son titulaire. Créer une seconde copie vérifiée.
- [ ] Différer le domaine canonique final, les 301 puis le sitemap et Search Console jusqu’aux validations prévues. Ne jamais activer une purge par effet de la bascule. Conserver le plan de retour sans suppression de volume.
