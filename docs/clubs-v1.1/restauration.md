# Restauration de Clubs V1.1

Le correctif `cdf786fd0bcb211adc8b9af704e7ab7daba9c164` centralise les deux définitions dans `app/sqlite_backup.py`. Le validateur autonome n’importe aucun module applicatif. La vérification normale et la quarantaine acceptent les anciennes bases où les deux tables sont absentes. Si l’une existe, les deux définitions doivent correspondre aux instructions SQL attendues, espaces de mise en forme normalisés. Les noms, types, contraintes NOT NULL, ordre des colonnes et des clés primaires et WITHOUT ROWID sont contrôlés. Une vue, une table seule ou une colonne supplémentaire entraîne un refus avant neutralisation des accès.

La copie conserve les classements y compris les erreurs de collecte. La quarantaine existante neutralise toujours les sessions et les suivis. Une restauration isolée doit rester sans jeton et sans collecte. Aucun changement de format, de clé, de chiffrement, de calendrier, de rétention ou de transfert S3.

## Vérification préalable obligatoire

Ce document décrit une intervention future. Aucune installation n’a été effectuée. **Ne jamais remplacer le validateur du VPS sans validation explicite de la révision, sauvegarde préalable vérifiée des données et copie de secours du validateur existant.** L’accord sur le code de la PR ne vaut pas autorisation d’intervention.

1. Conserver la collecte éteinte. Valider le correctif sur un poste isolé avec les tests de restauration et un exercice complet de reprise hors production. Conserver une archive pré-mise à jour vérifiée, incluant rotations.sqlite3 si présente, selon le [guide des sauvegardes](../sauvegardes-ovh.md).
2. Depuis un checkout propre de la révision approuvée, vérifier le fichier avec `git hash-object --path=app/sqlite_backup.py app/sqlite_backup.py`. Pour ce correctif, l’objet Git attendu est `91bca5b39477c89958fca2289157e15855a78798`. En cas de divergence, interrompre et réexaminer la version. Ne jamais écraser une révision plus récente avec ce fichier sans vérifier ses autres schémas.
3. Sur le **poste de reprise**, garder le checkout de secours et installer la version validée dans un dossier distinct. Exécuter les outils de récupération depuis cette racine, avec le Python et age prévus par le [plan de reprise](../plan-reprise-activite.md). Vérifier le chemin avec `python -c "import app.sqlite_backup as v; print(v.__file__)"`. Vérifier aussi toute copie autonome utilisée par un lanceur local. Les scripts et clés restent inchangés.
4. Sur le **VPS**, uniquement après les validations précédentes et autorisation d’intervention, attendre la fin de tout travail de sauvegarde ou de reprise. Depuis la racine approuvée, sauvegarder la copie hôte hors du répertoire applicatif. Préparer un fichier voisin et le publier par renommage atomique. Ne modifier ni les unités systemd ni leurs minuteries.

```bash
set -eu
dest=/usr/local/libexec/brawliprout/app/sqlite_backup.py
test "$(git hash-object --path=app/sqlite_backup.py app/sqlite_backup.py)" = 91bca5b39477c89958fca2289157e15855a78798
sudo test -f "$dest"
sudo test ! -L "$dest"
rescue=$(sudo mktemp -d /root/bstracker-validator.XXXXXXXX)
sudo cp -p "$dest" "$rescue/sqlite_backup.py"
sudo cmp "$dest" "$rescue/sqlite_backup.py"
printf 'Copie de secours %s\n' "$rescue/sqlite_backup.py"
stage=$(sudo mktemp "${dest}.XXXXXXXX")
sudo install -o root -g root -m 0644 app/sqlite_backup.py "$stage"
sudo cmp app/sqlite_backup.py "$stage"
sudo mv -T "$stage" "$dest"
sudo cmp app/sqlite_backup.py "$dest"
```

5. Depuis `/usr/local/libexec/brawliprout` sur l’hôte et depuis la racine de reprise sur le poste, exécuter ce contrôle avec l’interpréteur des outils. Vérifier le chemin affiché et conserver le résultat dans le compte rendu. Utiliser uniquement des copies isolées. Sur Windows, enregistrer le bloc dans un fichier de test et l’exécuter avec la racine approuvée dans PYTHONPATH.

```python
from pathlib import Path
import sqlite3
from app import sqlite_backup as v
print(Path(v.__file__).resolve())
assert Path(v.__file__).resolve() == Path("app/sqlite_backup.py").resolve()
with sqlite3.connect(":memory:") as db:
    v.verify_quarantine_schema(db)
    for sql in v.CLUB_RANK_SCHEMA.values():
        db.execute(sql)
    v.verify_quarantine_schema(db)
    db.execute("ALTER TABLE club_rank_runs ADD COLUMN extra TEXT")
    try:
        v.verify_quarantine_schema(db)
    except v.InvalidBackup:
        print("Rejet du schéma altéré confirmé")
    else:
        raise RuntimeError("Validateur incompatible")
```

6. Vérifier aussi l’image applicative approuvée qui fournit les auxiliaires Docker. Refaire une sauvegarde et une restauration sur volume vide isolé, jamais dans le volume source. Comparer les lignes de club_rank_runs, club_rank_points et les données de rotations avec l’instantané, contrôler les sessions vides et tracking à zéro. Le planificateur teste le validateur embarqué en mémoire et contrôle la paire locale avant réseau. Il ne peut pas attester à distance les installations autonomes. Garder BRAWL_CLUB_RANK_ENABLED à 0 tant que ces contrôles et les conditions Supercell restent à valider.

## Retour arrière

Désactiver la collecte avant tout retour d’image. Conserver les deux bases et le validateur compatible sur l’hôte et le poste. Le validateur de dev ee45e19 accepte la lecture standard avec les deux tables mais refuse leur quarantaine. Pour restaurer un tel lot, toujours le préparer avec les outils compatibles, même si l’application est revenue à une ancienne image. Ne supprimer aucune table. En cas d’échec de l’installation avant toute nouvelle donnée, restaurer la copie hôte validée par la même procédure de dépôt temporaire et renommage, puis refaire le contrôle sur archive ancienne. Si des lots V1.1 existent, conserver un environnement de reprise compatible pour eux.

## Qualification

Les tests de tests/test_club_history.py couvrent quatre allers-retours avec et sans paire de classements et avec et sans rotations. Le chiffrement age, la récupération et la quarantaine sont réels. Seul le volume final est simulé localement. Neuf variantes de schéma incompatibles sont refusées avant suppression des sessions. Un essai local du validateur extrait de ee45e19 vérifie le comportement décrit ci-dessus. L’exercice CI scripts/check_rotation_rollback.py vérifie sur volume Docker les classements et les rotations après passage de l’image courante à l’ancienne image de référence puis retour à la courante.
