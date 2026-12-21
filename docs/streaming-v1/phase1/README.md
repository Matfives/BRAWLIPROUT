# Streaming Studio · Alpha privée · Phase 1

La branche `feature/streaming-overlays-v1` part de `origin/dev` à `a5553ad`. La comparaison avec `origin/main` à `7e34228` n'a révélé qu'une différence documentaire dans PROJECT_CONTEXT.md, consulté sur main. Le commit local `21b37b5` contient le code et les tests Python. Aucun changement de fréquence, de collecteur ou de dépendance applicative.

## Prise en main

1. Dans Administration, ouvrir **Streaming Studio**. Choisir le tag d'un joueur déjà collecté. La sélection seule ne change ni le profil principal ni le suivi. L'en-tête affiche la date du relevé disponible au chargement du Studio.
2. Choisir Trophées, Classé, Objectif ou Mixte (six indicateurs au maximum). Adapter le bandeau, la carte, le panneau ou la version minimaliste. Le damier matérialise la transparence. Les dimensions affichées indiquent la taille souhaitée de la source, indépendamment du canevas du stream. Le rendu se réduit pour tenir dans une fenêtre plus petite.
3. **Créer l’URL OBS** enregistre aussi les réglages affichés. Copier immédiatement le lien privé dans une source navigateur HTTPS. Le lien complet ne sera plus affiché à la prochaine ouverture. Conserver cette URL hors des captures et des fichiers de scènes partagés. En cas de perte ou de fuite, régénérer le lien et remplacer celui de la source, ou le révoquer.
4. Pendant la diffusion, **Appliquer les modifications** conserve le lien existant. Les modifications restent locales avant cette action. Un changement de joueur recharge le formulaire, enregistrer les changements précédents avant de le faire.

Le moteur de session est réservé à la [phase 2](phase2.md). Durée maximale mémorisée de 2, 4, 6 ou 8 h, avec 4 h par défaut. Les commandes de session sont désactivées. Gains, résultats, séries et objectifs de victoires restent indisponibles. Un tiret indique une valeur inconnue. Après redémarrage, attendre que le cache du joueur soit alimenté par les parcours habituels. Le Studio ne force aucune collecte.

## Galerie de démonstration

Toutes les captures utilisent le profil fictif Orion dans une base de test isolée, avec des images de démonstration UX V2 locales. Les compositions utilisent un décor CSS simulé dans Edge. Aucun test OBS réel.

[Studio ordinateur](captures/studio-1280.jpg) · [Studio mobile](captures/studio-390.jpg) · [1920 × 1080](captures/horizontal.jpg) · [1080 × 1920](captures/vertical.jpg)

![Mixte](captures/mixte.png)

![Trophées](captures/trophees.png)
![Classé](captures/classe.png)

![Objectif dynamique](captures/objectif-dynamic.png)

[Gold](captures/objectif-gold.png) · [Ranked Neon](captures/objectif-neon.png) · [Multicolore](captures/objectif-rainbow.png) · [Personnalisé](captures/objectif-custom.png) · [Célébration](captures/celebration.png)

![Compteur et confettis en démonstration](captures/evenements.gif)

## Architecture et confidentialité

- `app/admin_pages.py` monte le Studio sous la dépendance administrateur existante. `app/streaming.py` vérifie le CSRF des commandes, valide les champs sur liste fermée et contrôle les droits dans la transaction d'écriture. Les routes de lecture utilisent SQLite en lecture seule et `Collector.latest`. Les images et libellés proviennent de `app/game_images.py`. Aucun seuil ELO calculé.
- `app/templates/streaming/` et `app/static/studio.*` isolent l'éditeur UX V2. `app/static/overlay.*` assure le même rendu des deux côtés. Le texte personnalisé est inséré comme texte. Les événements de démonstration ne quittent pas l'aperçu. Chaque événement est identifié localement pour éviter les répétitions. Les trois niveaux d'animation respectent la réduction des mouvements.
- Progression égale à 100 × (valeur − départ) / (cible − départ). Seule la longueur est bornée entre 0 et 100 %. Le texte garde les dépassements et les pertes au dixième inférieur. Départ supérieur ou égal à la cible refusé. Valeur manquante sans pourcentage. Seuils dynamiques à 25, 50, 75 et 100 %.
- `GET /overlay` sert un document autonome transparent, sans analyse d'audience. Le fragment après # contient 32 octets aléatoires encodés en base64url et ne figure pas dans le chemin HTTP. La source appelle uniquement `GET /overlay/state` avec Bearer, sans cookies ni redirections. Politique de contenu restrictive, aucun référent, images Brawlify avec initiale de secours. Le serveur ne retourne que la configuration graphique et les valeurs nécessaires, sans tag, heure de collecte, compte ou durée prévue.
- Une lecture toutes les cinq secondes après réponse, délai d'abandon de huit secondes. Un échec réseau ou 5xx laisse le dernier rendu visible. Une réponse 401, 403 ou 404 efface le rendu et arrête la boucle. La révocation empêche les nouvelles lectures immédiatement. Elle ne peut pas effacer une image déjà reçue hors ligne. Prévoir environ douze lectures par minute et par source. Vérifier en phase 3 que le proxy transmet Authorization sans journaliser sa valeur ni les corps de réponse et que les liens restent privés côté OBS.

## Sauvegarde et reprise

Une seule configuration par administrateur dans la base principale. Création à la première écriture. Schéma approuvé et vérifié dans `app/sqlite_backup.py`.

```sql
CREATE TABLE stream_overlays (
    account_id INTEGER PRIMARY KEY REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
    player_tag TEXT NOT NULL, config_json TEXT NOT NULL, token_hash TEXT UNIQUE
);
```

La table reste facultative pour les anciennes copies. Seule l'empreinte SHA-256 est stockée. Révocation et retrait du rôle administrateur la mettent à NULL. La suppression du compte supprime ses préférences. La restauration standard et la quarantaine neutralisent les empreintes pour empêcher la réactivation de liens révoqués depuis la sauvegarde. Après une reprise, recréer le lien et remplacer l'URL dans OBS.

Lors d'un futur déploiement validé, actualiser **avant la première écriture** la copie autonome du validateur sur le VPS depuis la révision retenue et utiliser le même fichier sur le poste de reprise. Commande prévue sur le VPS, non exécutée ici.

```sh
sudo install -o root -g root -m 0644 app/sqlite_backup.py /usr/local/libexec/brawliprout/app/sqlite_backup.py
```

Conserver ce validateur même en revenant à une image antérieure. Contrôler une copie restaurée isolément, préférences intactes et zéro empreinte active. Aucune modification du chiffrement, des clés, des minuteries ou du format des lots. Voir la [procédure de sauvegarde](../../sauvegardes-ovh.md).

## Validation

Voir les [résultats et procédures](tests.md). La compatibilité avec le navigateur intégré d'OBS, le transfert des en-têtes en HTTPS sur l'infrastructure cible et les essais prolongés sous charge restent à confirmer en phase 3. La décision attendue porte sur le rendu, l'ergonomie et la proposition de session.
