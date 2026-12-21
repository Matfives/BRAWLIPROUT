# Streaming V1 · Phase 3 · Studio multi-streamers

Le Studio reste gratuit et **réservé aux administrateurs par défaut**. L’ouverture aux bêta-testeurs ou à tous les comptes vérifiés se règle dans [le panneau de pilotage](captures/admin-1440.jpg). Ce travail local ne change aucun environnement déployé. La phase 4 reste à valider séparément.

[Architecture, quotas et sécurité](architecture.md) · [Schéma approuvé et migration](sqlite.md) · [Tests et mesures](tests.md)

## Découvrir le Studio

Dans le menu UX V2, ouvrir **Streaming Studio**. Un visiteur peut lire le guide. En mode public, il faut un compte connecté, une adresse vérifiée, un profil principal suivi et un accès non suspendu. Un utilisateur standard ne sélectionne aucun autre tag. Il peut personnaliser Trophées, Classé, Objectif ou Mixte, créer son URL privée, la coller dans une source navigateur OBS et démarrer son live. L’URL complète n’est présentée qu’à la création et à la régénération.

Le Studio indique le temps consommé sur le compte et sur le tag, le solde contraignant, la durée possible et la reprise estimée du quota. Le réglage initial est de huit heures sur 24 heures glissantes, avec une durée proposée de quatre heures. Le changement de présentation conserve le lien et le bilan. L’arrêt du live fige le dernier relevé. La fermeture du lecteur ne vaut pas arrêt.

| Captures sur données simulées | Ordinateur | Mobile |
| --- | --- | --- |
| Studio du membre vérifié | [1 440 px](captures/user-1440.jpg) | [390 px](captures/user-390.jpg) |
| Supervision de cinq lives | [1 440 px](captures/admin-1440.jpg) | [390 px](captures/admin-390.jpg) |

## Administration

**Administration → Pilotage Streaming** ouvre `/admin/streaming/pilotage`. Le lien **Mon Studio** conserve l’éditeur de phase 2. Les modes disponibles sont désactivé, administrateurs, bêta sur invitation et comptes vérifiés. Utiliser le numéro indiqué dans la liste des utilisateurs pour une autorisation, un retrait, une suspension ou un rétablissement. Les opérations sensibles nécessitent une confirmation.

Par défaut, dix places et une échéance de 60 s après le relevé précédent. Une seule réservation par compte et par tag, y compris pour les administrateurs. Les limites réseau internes protègent le cycle normal à 900 s. La supervision présente les compteurs d’appels réellement observés et une projection distincte à capacité maximale. Les chiffres de la capture correspondent à deux cycles simulés sur cinq lives.

L’arrêt forcé concerne uniquement le live sélectionné. Une baisse de capacité laisse les lives déjà actifs se terminer. L’arrêt d’urgence ferme les sessions, révoque les liens et désactive la fonctionnalité, sans modifier la cadence de suivi normal.

## Développement

La branche `feature/streaming-overlays-v1` reprend le commit `4ef1a35`. Le commit `3bb8a8e` contient le code et les tests Python de cette phase.

| Fichiers sous app/ | Responsabilité |
| --- | --- |
| stream_policy.py, sqlite_backup.py | Migration, éligibilité, accès, quota et contrôle autonome des copies |
| stream_engine.py, collection.py | Échéances par tag, arbitrage et protection des départs |
| accounts.py, account_deletion.py | Révocation à la modification du profil, intervalles temporaires après suppression |
| streaming.py, stream_admin.py, admin_pages.py, main.py, analytics.py | Routes, transactions, confidentialité et supervision |
| templates/streaming/, templates/ux/, static/studio.js et static/studio.css | Présentation, menu, guide, indicateurs, commandes et administration |

Le rendu partagé des quatre overlays et le calcul des événements de phase 2 restent en place. Les tests précédents ont été adaptés à la sélection d’un tag déjà suivi et aux échéances multiples. Les scripts de validation graphique réutilisent les dépendances de test locales. Aucune nouvelle dépendance en production.

## Limites et préparation de la phase 4

1. **Avant ouverture**, confirmer manuellement les captures et conserver le mode administrateurs. Vérifier la lisibilité de la signature et des chiffres dans OBS réel, avec plusieurs scènes, une perte réseau et des changements de source. Aucune compatibilité TikTok LIVE Studio n’a été établie.
2. **Infrastructure**, confirmer un seul processus planificateur. Les index protègent les réservations en base. Les limites réseau et les échéances restent propres au processus. Une seconde instance pourrait interrompre les lives de la première au démarrage. Aucun changement de topologie prévu.
3. **Sécurité**, contrôler la configuration HTTPS réelle, la transmission de Bearer sans journalisation, l’origine des adresses clientes derrière le proxy et les réseaux partagés. Répéter une révocation pendant une déconnexion. Un lecteur hors ligne peut conserver l’image déjà reçue.
4. **Restauration**, actualiser le validateur sur le VPS et le poste de reprise avant toute mise en service. Rejouer les scénarios Linux, les liens symboliques, systemd et une reprise chiffrée externalisée isolée. Vérifier la durée des quotas, les liens révoqués et l’absence de reprise accélérée. Voir [la procédure](sqlite.md).
5. **Charge**, mesurer sur des lives prolongés la latence des lectures, les verrous SQLite, les dépassements d’échéance, le débit réel et la disponibilité du cycle normal. Les scénarios courts à dix streamers ne valident pas cinquante sessions en production. Conserver une capacité prudente et commencer par une bêta limitée après validation.

Les limites de couverture du journal de 25 parties, les variations entre relevés et les saisons non identifiables décrites en [phase 2](../phase2/README.md) restent applicables.
