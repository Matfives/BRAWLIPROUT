# Streaming Studio · Phase 2

Cette phase ajoute les sessions, la collecte accélérée, les statistiques, les animations sur événements et l’historique à l’alpha privée de la phase 1. La branche locale `feature/streaming-overlays-v1` reprend `77dce14`. Le code et les tests Python sont dans `1d76e37`. Pas de changement d’infrastructure ni de nouvelle dépendance applicative.

[Architecture et schéma SQLite validé](architecture.md) · [Tests et consommation API](tests.md) · [Préparation de la phase 3](#préparation-de-la-phase-3)

## Utilisation

1. Dans Administration, ouvrir **Streaming Studio** et choisir le tag du joueur. Sélectionner la durée et les indicateurs. Créer le lien privé une seule fois si nécessaire.
2. **Démarrer** enregistre les réglages, réserve la session et déclenche la première collecte. Le tag devient fixe. L’aperçu peut afficher des tirets pendant l’attente du premier résultat. Le Studio indique le dernier succès complet, la prochaine échéance estimée, les erreurs et la durée restante.
3. **Appliquer les modifications** ajuste le rendu sans changer le lien ou le bilan. Les raccourcis +500 et +1000 prennent comme départ les trophées actuellement affichés. L’objectif de victoires utilise le total des deux catégories. Les données de démonstration restent confinées à l’aperçu.
4. **Actualiser les statistiques** permet une demande manuelle soumise à l’arbitrage. **Prolonger** ajoute une heure, jusqu’à huit heures au total. **Réinitialiser** demande confirmation, archive le live puis démarre une nouvelle session. **Terminer** fige le dernier bilan reçu. Fermer OBS ne termine pas le live.
5. Ouvrir une ligne de l’historique pour consulter le bilan, les valeurs de départ, la couverture et le motif de clôture.

## Galerie

Captures Edge avec profils et journaux fictifs isolés. Les valeurs sont calculées par le moteur sur ces entrées simulées. Les animations proviennent du flux de test de la source navigateur. OBS et Supercell réels restent hors de cette validation.

[Studio en session sur ordinateur](captures/studio-1440.jpg) · [Version mobile](captures/studio-390.jpg)

![Composition Mixte et objectif dépassé](captures/mixte.png)

![Variation globale entre deux relevés](captures/variation.png)

![Objectif atteint](captures/objectif.png)

![Bilan terminé avec un changement de saison](captures/bilan.png)

Le scénario de bilan comprend cinq parties, deux victoires, une défaite, une égalité et un résultat inconnu. Le taux de victoire est de 2 sur 3, soit 66,7 %. La baisse brute d’ELO après changement de saison ne produit aucune perte dans le bilan.

## Limites identifiées

- L’application suppose un seul processus planificateur. SQLite protège l’unicité de la session. Le cache, les tâches et la pause API sont en mémoire. Un déploiement multiprocessus nécessiterait de coordonner ces éléments et le traitement des redémarrages.
- Le journal Supercell peut manquer des parties au-delà des 25 dernières. Les séries reflètent les parties observées. Une rupture de saison sans identifiant exploitable ne peut pas être confirmée. Un arrêt ne lance aucune collecte finale, le dernier intervalle non relevé peut donc ne pas figurer dans le bilan.
- Un objectif dépassé peut afficher plus de 100 %. La barre visuelle est plafonnée. Le nombre d’animations consécutives est borné. Les événements anciens ou excédentaires ne sont pas tous rejoués.
- L’historique complet est chargé à l’ouverture du Studio et après une commande. Les rafraîchissements périodiques ne demandent que la dernière ligne. Évaluer la pagination avant une ouverture à davantage de comptes.
- L’intervalle de cinq secondes est celui de la lecture du rendu. Il ne rend pas les observations de jeu plus fréquentes. En cas de panne, une image déjà reçue peut rester visible hors ligne même si le lien a été révoqué.

## Préparation de la phase 3

Attendre la validation graphique et technique avant ces opérations.

1. Confirmer le rendu sur OBS réel, avec transparence, scènes horizontales et verticales, réouverture, perte de réseau, chargement des images, plusieurs lecteurs et changement de modèle. Contrôler les délais de révocation et l’absence de rejeu.
2. Tester sous Linux les droits, les liens symboliques, systemd et les restaurations isolées. Vérifier le transfert de l’en-tête Authorization en HTTPS sans journaliser sa valeur, les réponses privées ou les liens complets. Garder les sources OBS et leurs exports de scènes confidentiels.
3. Mesurer sur un live prolongé la durée d’archivage, les verrous SQLite, les temps de réponse et la mémoire. Confirmer le fonctionnement à un seul ordonnanceur et les métriques par origine, y compris au retour d’un 429.
4. Avant toute future mise en service approuvée, installer la révision retenue de `app/sqlite_backup.py` sur le VPS et utiliser la même sur le poste de reprise. Garder ce validateur même en cas de retour à une ancienne image. La commande prévue sur le VPS figure ci-dessous. Elle n’a pas été exécutée.

```sh
sudo install -o root -g root -m 0644 app/sqlite_backup.py /usr/local/libexec/brawliprout/app/sqlite_backup.py
```

5. Tester une sauvegarde antérieure, puis une copie comportant une session active. Vérifier que les bilans sont conservés, qu’aucune ligne active ni empreinte de jeton ne subsiste en reprise et que la source originale est intacte. Après une reprise effective, générer un nouveau lien et le remplacer dans OBS. Aucun changement de clé, de chiffrement ni de format de lot.

Voir la [procédure de sauvegarde existante](../../sauvegardes-ovh.md).
