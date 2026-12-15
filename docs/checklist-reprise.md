# Checklist d’urgence BRAWLIPROUT

- [ ] Depuis un poste sain, couper les anciens accès et révoquer notamment l’identité d’envoi S3, les clés applicatives et les accès compromis.
- [ ] Protéger les versions S3 et les journaux. Noter la première heure plausible de compromission.
- [ ] Retrouver la version Git approuvée, l’identité S3 de lecture, la clé privée `age` hors serveur et les preuves de provenance.
- [ ] Sélectionner un lot antérieur à l’incident, vérifier sa provenance et récupérer l’archive et son manifeste, par version si disponible.
- [ ] Déchiffrer sur la machine de confiance. Valider le gzip, le schéma SQLite et la quarantaine. À la moindre erreur, essayer un autre lot vérifié.
- [ ] Reconstruire Docker sur un serveur vierge. Créer de nouveaux secrets et importer uniquement le lot en quarantaine dans un volume neuf.
- [ ] Vérifier Caddy via le tunnel SSH, `/local`, les relations SQLite, les données et le blocage des anciens accès.
- [ ] Inscrire puis autoriser explicitement le nouvel administrateur vérifié. Garder les anciennes identités bloquées jusqu’au rapprochement.
- [ ] Préparer un retour arrière et vérifier une sauvegarde indépendante du candidat. Mesurer l’ancienneté des données et la durée de la reprise.
- [ ] Autoriser la bascule seulement après validation. Si un contrôle échoue, remettre le service en maintenance et conserver le volume pour diagnostic.

[Commandes et procédure complète](plan-reprise-activite.md)
