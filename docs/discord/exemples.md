# Galerie Discord BSTracker V1.1

Ces 14 images de 1 080 × 1 080 pixels sont des PNG réels produits hors ligne avec les données **fictives** de Nova, Orion et Éclipse. Les dates font partie du scénario. Aucun de ces profils ne représente un utilisateur réel du site. Les illustrations proviennent des ressources locales du projet.

## Profil complet de Nova

La commande `/profil-complet tag:2ABC123` rassemble cinq pièces jointes. Le suivi simulé couvre la période du 29 juin au 26 décembre 2026.

| 1 · Identité | 2 · Courbes |
| --- | --- |
| ![Identité](demo/profil-complet-1.png) | ![Trophées, prestige et ELO](demo/profil-complet-2.png) |
| **3 · Archives et meilleurs taux** | **4 · Brawlers, modes et cartes** |
| ![Bilan global](demo/profil-complet-3.png) | ![Volumes et taux](demo/profil-complet-4.png) |
| **5 · Coéquipiers et parties récentes** | |
| ![Équipe et dernières parties](demo/profil-complet-5.png) | Le journal complet reste accessible avec `/historique`. |

## Joueurs et compétition

| `/profil tag:2ABC123` | `/stats tag:2ABC123` |
| --- | --- |
| ![Profil](demo/profil.png) | ![Sept derniers jours](demo/stats.png) |
| **/progression · 90 jours** | **/ranked** |
| ![Progression](demo/progression.png) | ![Classé](demo/ranked.png) |
| **/brawlers · taux** | **/recap** |
| ![Classement des brawlers](demo/brawlers.png) | ![Récap hebdomadaire](demo/recap.png) |

## Communauté

| `/club tag:2CLUB` | `/classement tag_club:2CLUB` |
| --- | --- |
| ![Club](demo/club.png) | ![Classement](demo/classement.png) |

### /comparer 2ABC123 8XYZ456

![Comparaison des deux profils](demo/comparer.png)

## Commandes interactives

- `/aide` présente les commandes, les réglages et la portée des statistiques en privé.
- `/config voir` résume les salons autorisés, la visibilité et le club. Seules les personnes autorisées voient les réglages.
- `/historique tag:2ABC123 page:1` présente cinq parties sur la première des 373 pages. La première ligne associe la victoire du 26/12/2026 à 17h50, Brawl Ball, Stade, Poco et +8 trophées. Les boutons Précédent et Suivant relisent chacun une page du fournisseur.

## Reproduire les images

Dans l’environnement Python du bot, depuis `discord_bot/`, l’exemple PowerShell suivant réécrit uniquement les fichiers de démonstration de la galerie.

```powershell
foreach ($nom in 'profil','profil-complet','stats','ranked','recap','progression','brawlers') {
    .\.venv\Scripts\python.exe -m bstracker preview $nom 2ABC123 --period 90 --sort taux --png ../docs/discord/demo
}
foreach ($nom in 'club','classement') {
    .\.venv\Scripts\python.exe -m bstracker preview $nom 2CLUB --png ../docs/discord/demo
}
.\.venv\Scripts\python.exe -m bstracker preview comparer 2ABC123 8XYZ456 --png ../docs/discord/demo
```

[Installation et commandes](../../discord_bot/README.md) · [Contrat API](api.md) · [Contraintes d’exploitation](exploitation.md)
