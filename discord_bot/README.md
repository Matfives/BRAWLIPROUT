# BSTracker sur Discord · V1 locale

Bot gratuit en français, indépendant de Supercell. Développement sur la référence `ef8747c607c699d2d58796596b8a38969afbd201`. **Le backend de cette révision ne fournit pas encore l’API proposée.** Les aperçus fonctionnent hors ligne avec des données fictives. La connexion réelle reste réservée à une recette autorisée.

[Exemples des neuf commandes](../docs/discord/exemples.md) · [Contrat HTTP](../docs/discord/api.md) · [Exploitation et V2](../docs/discord/exploitation.md)

## Essayer localement

Depuis la racine du worktree, avec Python 3.14. Aucun secret, fichier .env ou service à démarrer. Seule l’installation initiale des dépendances nécessite un accès au registre Python.

### PowerShell

```powershell
Set-Location discord_bot
python -m venv .venv
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m bstracker preview aide
.\.venv\Scripts\python.exe -m bstracker preview stats '#2abc123'
.\.venv\Scripts\python.exe -m bstracker preview historique 2ABC123 --page 2
.\.venv\Scripts\python.exe -m bstracker schema profil
```

### Linux

```sh
cd discord_bot
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m bstracker preview comparer 2ABC123 8XYZ456
.venv/bin/python -m bstracker preview classement 2CLUB --page 2
```

Les arguments du mode `preview` sont positionnels, sans barre oblique. Citer un tag commençant par # dans le terminal. `2ABC123` donne un bilan complet, `8XYZ456` dispose d’une fiche avec historique vide. Les autres tags joueurs renvoient une erreur. `schema` imprime le JSON Schema d’une réponse métier. Les tests utilisent unittest, des interactions simulées et un serveur temporaire sur 127.0.0.1. Les dépendances du site restent séparées.

### Docker indépendant

Depuis `discord_bot/`, pour une future vérification sur un poste équipé de Docker.

```sh
docker build -t bstracker-discord:local .
docker run --rm --network none bstracker-discord:local
docker run --rm --network none bstracker-discord:local preview club 2CLUB
```

L’image démarre sur une démonstration qui se termine après affichage de l’aide. Elle tourne sans privilèges, sans port entrant, sans volume SQLite et sans fichier de configuration embarqué.

## Commandes

| Commande Discord | Contenu et limites |
| --- | --- |
| `/aide` | Guide, exemples et lecture du taux de victoire |
| `/profil tag:2ABC123` | Pseudo, trophées, record, niveau, victoires 3c3 et club |
| `/stats tag:2ABC123` | Sept jours glissants, première et dernière parties observées, bilan tous types, brawlers et modes à trophées |
| `/ranked tag:2ABC123` | Dernier rang et ELO, évolution datée si disponible, bilan classé archivé |
| `/historique tag:2ABC123` | Jusqu’à 25 parties, cinq par page, mode, carte, brawler, résultat, placement et variation |
| `/club tag:2CLUB` | Trophées officiels, effectif, seuil et variation à sept jours |
| `/classement tag_club:2CLUB` | Membres visibles par trophées décroissants, égalités par tag, valeurs absentes en fin de liste |
| `/comparer tag1:2ABC123 tag2:8XYZ456` | Deux fiches et dates de relevé distinctes dans une seule réponse |
| `/recap tag:2ABC123` | Dernière semaine terminée à trophées, progression, série et brawler favori |

Les réponses sont éphémères et réservées à l’auteur sur un serveur. Le titre mène à la page publique et la comparaison contient deux liens individuels. Le bot n’ouvre pas ces pages. Les boutons restent utilisables deux minutes par page et relisent les données à chaque clic. L’ordre peut changer entre deux pages. Un tiret indique une valeur indisponible. Zéro reste visible. Heures de Paris, archives potentiellement incomplètes.

## Organisation

- `commands.py` enregistre les commandes, diffère la réponse avant tout appel métier et isole les boutons par serveur et utilisateur. [discord.py 2.7.1](https://pypi.org/project/discord.py/2.7.1/) fournit directement les [commandes et vues asynchrones](https://discordpy.readthedocs.io/en/stable/interactions/api.html). Cette bibliothèque maintenue permet de tester les callbacks sans ouvrir de session Discord et de réutiliser aiohttp pour le transport.
- `service.py` normalise les tags, borne les requêtes et conserve uniquement des absences temporaires. `provider.py` réalise les GET et vérifie l’identité de la réponse. `models.py` définit les schémas stricts et le taux de victoire. `demo.py` ne sert qu’au développement.
- `render.py` rassemble les libellés, formats français et liens. Les embeds utilisent l’accent doré, un repère noir et des champs sur une colonne. Le thème du client contrôle le fond. Les erreurs utilisent un accent noir. Une traduction future devra aussi couvrir les descriptions et erreurs de commande.
- `config.py` lit uniquement les variables explicitement prévues en mode connecté. `__main__.py` sépare les trois modes. Aucune dépendance vers `app/`, aucune collecte.

Discord demande une [réponse initiale sous trois secondes](https://docs.discord.com/developers/interactions/receiving-and-responding). Le bot diffère dès l’entrée, puis modifie la réponse d’origine. Les tests contrôlent les [limites des embeds](https://docs.discord.com/developers/resources/message#embed-object-embed-limits), y compris avec des caractères Unicode longs. La latence réelle et le rendu sur téléphone restent à contrôler.
