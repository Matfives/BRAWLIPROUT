# Sauvegardes et reprise

## Contrôles effectués

| Copie en entrée | Contrôle local |
|---|---|
| Sans Streaming | Copie SQLite puis préparation en quarantaine sans exiger les nouvelles tables |
| Phase 1, configuration seule | Restauration standard et quarantaine, JSON identique, jeton neutralisé |
| Phase 2, ancienne unicité globale | Contrôle des anciens objets, restauration dans les deux modes, migration au démarrage, identifiant conservé, motif `restored` |
| Phase 3 | Deux sessions actives, une terminée, deux liens actifs et un révoqué. Conservation du contenu des trois bilans et des configurations. Zéro session active, zéro empreinte de lien. Un intervalle conservé et un expiré supprimé |
| Erreurs structurelles | Rejet d’un index manquant ou d’une colonne inattendue. Annulation de migration sur relation invalide |

Le test `test_encrypted_multistream_recovery` fabrique une base de test et un lot pré-déploiement. Il chiffre avec l’exécutable age et une identité temporaire, envoie les deux objets avec le SDK réel vers un simulateur S3 HTTPS local, puis récupère les octets stockés dans ce simulateur. Le déchiffrement, le contrôle du manifeste et les restaurations sur deux volumes simulés sont réels côté Python. Les autres tests de reprise exercent le client de téléchargement. Aucun accès au fournisseur, aucune clé utilisateur, aucun vrai moteur Docker. `PRAGMA integrity_check` est vérifié après reprise. Une reprise ne réactive pas la collecte accélérée.

Le module `app/sqlite_backup.py` conserve le contrat approuvé. Les objets des sessions doivent former un ensemble complet de phase 2 ou 3 lorsqu’ils existent. Le contrôle complémentaire de la table des overlays est indépendant. Aucune modification du schéma, du format de sauvegarde, des clés ou des minuteries dans cette phase.

## Rétention

Les intervalles de comptes effacés restent utiles au maximum jusqu’à 24 heures après leur fin. Le filtrage est immédiat, la suppression physique est périodique. Il s’agit de données pseudonymisées avec sel en base. Les copies déjà réalisées ont leur propre cycle de vie. Par défaut, 7 jours pour les lots quotidiens, 28 jours pour les hebdomadaires et 14 jours pour les pré-déploiements, jusqu’au prochain passage réussi. Les versions distantes, les copies manuelles et les règles de rétention du fournisseur se contrôlent séparément.

Une ancienne copie ne peut pas contenir les consommations, révocations ou suppressions intervenues après sa création. Une session enregistrée en cours peut au contraire être comptée jusqu’à son échéance. Après restauration, vérifier les comptes, les accès bêta, les suspensions et le mode restauré avant toute réouverture. Si le quota récent est incertain, désactiver le Studio pendant une fenêtre complète de 24 h. Régénérer les liens individuellement après validation. La quarantaine neutralise en plus les accès des comptes et retire les droits administratifs. Ne pas utiliser cette base telle quelle comme site public.

## À confirmer sur Linux

1. Rejouer la CI de sauvegarde, reprise, permissions et systemd. Vérifier les liens symboliques, les groupes, les montages de credentials et les propriétaires du volume.
2. Actualiser le validateur sur les deux postes selon la [procédure](exploitation.md). Vérifier que l’image applicative utilisée par l’outil de sauvegarde admet elle aussi le schéma.
3. Vérifier un nouveau lot local et ses deux reçus externes. Depuis une machine de confiance distincte, inventorier, télécharger et déchiffrer le lot exact. Comparer les contrôles d’intégrité et les nombres d’archives sans afficher de données de compte. Ne jamais déposer la clé de reprise sur le VPS.

Références du dépôt · [sauvegardes OVH](../../sauvegardes-ovh.md) · [chiffrement](../../sauvegardes-chiffrees.md) · [externalisation](../../sauvegardes-externalisees.md) · [plan de reprise](../../plan-reprise-activite.md).
