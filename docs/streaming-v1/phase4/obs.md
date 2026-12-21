# OBS Studio et parcours de diffusion

## Essai réel local

OBS Studio 32.0.4 pour Windows, navigateur intégré CEF 127, copie portable temporaire du logiciel installé. Trois véritables sources `browser_source` actives simultanément dans une scène isolée, sans flux sortant ni enregistrement. L’essai utilise le HTML, le CSS et le JavaScript de l’application, servis sur la boucle locale HTTP, avec une sonde DOM ajoutée à la fin du script de test. L’état est fourni par un serveur de démonstration reconnaissant trois identités fictives distinctes. Aucun compte de production ni export de scène conservé.

| Contrôle | Constat |
|---|---|
| 1 920 × 1 080, 1 080 × 1 920 et 680 × 235 | Trois tailles internes confirmées par le navigateur OBS |
| Fragment et Bearer | Neuf demandes identifiées par source au premier essai. Rendu uniquement après réception de l’en-tête attendu |
| Transparence et marque | Fond calculé transparent. Signature présente avec dimensions non nulles dans la fenêtre, y compris pendant la célébration |
| Modèles et styles | Trophées, Classé, Mixte et Objectif. Barres dynamique, dorée, néon, multicolore et personnalisée. Les quatre dispositions sont passées dans les trois fenêtres |
| Modification en direct | Changement de cible, de modèle et d’apparence en conservant la même source |
| Événements | Événement initial ignoré, apparition de la célébration suivante, disparition puis réouverture de la même scène dans OBS avec le dernier événement réinjecté sans rejeu |
| Indisponibilité et révocation | Réponse 503 puis reprise. Essai complémentaire avec fermeture de la connexion. Les trois rendus se vident après réponse 404 |

Le premier démarrage de la copie minimale ne chargeait pas le service OBS. Les essais concluants ont rétabli ses modules de service installés dans la copie temporaire. Les interactions avec les comptes et les révocations réelles du serveur applicatif ont été vérifiées dans Edge et FastAPI séparément. La sonde OBS ne valide ni le compositing sur une vraie partie ni la qualité visuelle après compression ni le trajet HTTPS via OVH. TikTok LIVE Studio reste non garanti.

## À reproduire lors de l’alpha HTTPS

1. En mode administrateurs, choisir un profil suivi et créer l’URL hors capture. Garder la source et les fichiers de scène privés. Ne jamais coller le lien dans une ligne de commande ou un rapport.
2. Dans OBS, ajouter une source navigateur sur un fond de jeu. Coller le lien complet avec son fragment. Tester les deux canevas puis les dimensions proposées par le Studio. Contrôler la lisibilité à la taille de sortie, y compris la signature, les écussons et l’animation.
3. Démarrer le live, comparer le premier relevé au profil puis modifier l’objectif et la présentation. Vérifier la mise à jour sans redémarrage, la conservation de la session et l’absence de hausse des appels Supercell en dupliquant la source.
4. Fermer puis rouvrir la scène, interrompre brièvement la connexion du lecteur de test, vérifier la conservation du dernier rendu puis la reprise sans répétition.
5. Terminer, comparer au dernier succès, ouvrir le bilan et régénérer le lien. Vérifier que l’ancienne source disparaît dès sa prochaine lecture en ligne et que seule la nouvelle fonctionne.

## Captures finales

Captures **Edge** sur données fictives, sans jeton. Les compositions suivantes illustrent le rendu attendu, indépendamment de la sonde OBS.

[Studio ordinateur](captures/user-1440.jpg) · [Studio mobile](captures/user-390.jpg) · [Pilotage ordinateur](captures/admin-1440.jpg) · [Pilotage mobile](captures/admin-390.jpg)

[Composition horizontale](captures/horizontal.jpg) · [Composition verticale](captures/vertical.jpg) · [Célébration](captures/objectif.png) · [Bilan](captures/bilan.png)
