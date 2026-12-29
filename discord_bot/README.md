# BSTracker sur Discord · V1.5

[Installation gratuite, activation, supervision et retour privé](../docs/discord/public-v15.md)

[Qualification V1.4](../docs/discord/qualification-v14.md) · [Mesures V1.3](../docs/discord/qualification.md) · [Installation, retrait et bêta privée](../docs/discord/installation.md)

Bot indépendant et francophone. Douze commandes utilisateur, dont dix avec cartes PNG, et un groupe administratif. La branche locale fournit le bot et un fournisseur fictif. **Les onze opérations FastAPI ont été raccordées et testées sur des données synthétiques.** Les envois réels restent à tester. [Recette de bout en bout et préparation V1.3](../docs/discord/integration.md). Aucun appel Supercell, accès aux comptes, navigateur ou volume SQLite du site.

[Galerie de démonstration](../docs/discord/exemples.md) · [Contrat HTTP](../docs/discord/api.md) · [Stockage, ressources et mise en service](../docs/discord/exploitation.md)

## Essayer hors ligne

Depuis la racine du worktree, avec Python 3.14. Seule l’installation initiale des dépendances nécessite le registre Python. Aucun jeton. L’aperçu affiche l’embed JSON. L’option `--png` écrit les cartes fictives dans le dossier spécifié, en remplaçant les exemples de même nom. Le mode connecté ne les écrit jamais sur disque.

### Windows PowerShell

```powershell
Set-Location discord_bot
python -m venv .venv
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -W error -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m bstracker preview aide
.\.venv\Scripts\python.exe -m bstracker preview profil-complet '#2abc123' --png .\build
.\.venv\Scripts\python.exe -m bstracker preview progression 2ABC123 --period 90 --png .\build
.\.venv\Scripts\python.exe -m bstracker preview brawlers 2ABC123 --sort taux --png .\build
.\.venv\Scripts\python.exe -m bstracker preview historique 2ABC123 --page 373
.\.venv\Scripts\python.exe -m bstracker schema profil-complet
```

### Linux

```sh
cd discord_bot
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -W error -m unittest discover -s tests -v
.venv/bin/python -m bstracker preview comparer 2ABC123 8XYZ456 --png build
.venv/bin/python -m bstracker preview classement 2CLUB --page 2 --png build
```

Les arguments du mode `preview` sont positionnels. Citer les tags précédés de #. `2ABC123` possède un rapport riche, `8XYZ456` une fiche sans historique, `2CLUB` un club de six membres, `RETIRE` simule une opposition et `PANNE` un service indisponible. `schema` imprime le JSON Schema d’une des onze réponses. Les tests utilisent unittest et un serveur temporaire sur la boucle locale.

### Conteneur indépendant

Depuis `discord_bot/`, sur un poste équipé de Docker. La commande par défaut produit un aperçu puis s’arrête.

```sh
docker build -t bstracker-discord:local .
docker run --rm --network none bstracker-discord:local
docker run --rm --network none bstracker-discord:local preview club 2CLUB --png /tmp
```

L’image utilise un utilisateur non privilégié et contient les ressources graphiques. Pour une future connexion autorisée, monter un volume persistant dédié sur `/state`, accessible à UID/GID 10001, et injecter les variables de [.env.example](.env.example). Voir la [checklist de recette](../docs/discord/exploitation.md). Ne jamais réutiliser le fichier .env ou le volume de données du site.

## Installer dans un serveur

1. Un responsable ajoute l’application dédiée via son lien d’installation de serveur, fourni par le propriétaire. Prévoir les portées bot et applications.commands. Aucun droit administrateur ni intent privilégié.
2. Dans Discord, un membre disposant de **Gérer le serveur** lance `/config ajouter salon:#statistiques`. Répéter pour chaque salon textuel autorisé. Les fils et salons vocaux ne sont pas inclus.
3. Vérifier `/config voir`, puis tester `/profil tag:2ABC123 prive:Vrai`. Le résultat par défaut est public dans un salon autorisé. Pour un serveur privé, choisir `/config visibilite mode:privee` avant d’ouvrir les salons.
4. Si nécessaire, associer un club par `/config club tag:2CLUB`. Les commandes club et classement pourront ensuite être utilisées sans tag.

| Sous-commande privée | Action |
| --- | --- |
| `/config voir` | Lister salons, visibilité et club |
| `/config ajouter salon` | Autoriser un salon de ce serveur, maximum 25 |
| `/config retirer salon` | Fermer un salon. Retirer le dernier ferme tous les accès statistiques. |
| `/config visibilite mode` | Choisir publique ou privee |
| `/config club [tag]` | Associer ou, sans argument, dissocier le club |
| `/config reinitialiser confirmer:Vrai` | Supprimer les réglages de ce seul serveur |

## Commandes utilisateur

L’option `prive:Vrai` est disponible pour chaque commande statistique. Hors salon autorisé, même une demande privée est bloquée. L’aide et la configuration restent privées. Un tag joueur est requis en V1.2. Les profils peuvent être recherchés avec ou sans dièse.

| Commande | Contenu |
| --- | --- |
| `/aide` | Installation, fonctionnement, confidentialité et exemples |
| `/profil tag` | Carte d’identité, club, niveau, trophées, record, prestige, rang, ELO, brawlers et victoires de carrière disponibles |
| `/profil-complet tag` | Cinq PNG · identité, courbes, bilan, détails par volume, coéquipiers et parties récentes |
| `/progression tag periode` | 7 jours par défaut, 30, 90 ou tout le suivi. Trophées, ELO, gains et pertes observés, volume et taux |
| `/stats tag` | Sept jours glissants tous types, dates réellement observées, brawlers et modes à trophées |
| `/ranked tag` | Rang, ELO, variation datée, résultats classés et meilleurs brawler, mode et carte éligibles |
| `/brawlers tag tri` | Six premiers selon trophees, progression, parties ou taux. Au moins dix résultats décisifs pour classer par taux. |
| `/historique tag page` | Journal texte, cinq entrées par page, accès direct et boutons. Jusqu’à un million de pages. |
| `/club [tag]` | Effectif, activité, seuil, trophées, évolution et meilleurs membres visibles |
| `/classement [tag_club]` | Cinq membres par PNG, trophées décroissants, égalités par tag, valeurs manquantes en fin de liste |
| `/comparer tag1 tag2` | Totaux de carrière comparables, relevé daté pour chacun, liens vers les deux joueurs |
| `/recap tag` | Dernière semaine terminée à trophées, courbe, écart, série et brawler favori |

Les titres des embeds ouvrent les pages publiques. Le bot n’ouvre pas ces pages. Les boutons sont réservés au demandeur pendant 120 secondes d’inactivité par page. Les relevés sont affichés en heure de Paris. Les archives peuvent être partielles, même sur la période complète. Un tiret indique une valeur indisponible. Zéro reste visible.

## Organisation

- `commands.py` et `guilds.py` gèrent commandes, boutons, permissions et salons. [discord.py](https://pypi.org/project/discord.py/2.7.1/) fournit les [interactions asynchrones](https://discordpy.readthedocs.io/en/stable/interactions/api.html). L’accusé de réception privé précède la lecture des données pour respecter le [délai initial](https://docs.discord.com/developers/interactions/receiving-and-responding).
- `service.py` valide les entrées et les quotas. `provider.py` effectue les GET via aiohttp. `models.py` définit les schémas stricts et le taux de victoire. `demo.py` sert uniquement aux essais.
- `render.py` gère les embeds, `canvas.py` les primitives et les courbes, `cards.py` les compositions et le budget de rendu. Le texte français pourra être extrait pour la traduction.
- `config.py` et `__main__.py` distinguent les modes preview, schema et connect. Le mode connecté ne bascule jamais sur les données fictives.
