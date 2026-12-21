# Résultats de validation locale

| Contrôle | Résultat |
| --- | --- |
| Python ciblé, Studio, administration et navigation UX V2 | 23 réussis |
| Suite Python complète sous Windows | 706 réussis, 4 ignorés, 0 échec en 194,50 s |
| Edge avec Playwright, HTML TestClient et transport simulé | 96 combinaisons sans débordement horizontal du document, signature présente |
| Animations et source navigateur simulée | Réussite, aucune erreur JavaScript remontée |

Un avertissement de dépréciation du couple Starlette TestClient et httpx. Deux scénarios de liens symboliques indisponibles sur ce poste et deux contrôles propres à systemd (LoadCredential et groupes de lecture) à rejouer sur Linux dans test_offsite_backup.py et test_offsite_recovery.py.

## Couverture

- TestClient sur SQLite temporaire. Redirection visiteur, refus utilisateur, administrateur, CSRF, données invalides, quatre modèles, sauvegarde des préférences, rotation, révocation, retrait et réattribution du rôle, filtrage des données, lecture sans session et zéro appel Supercell observé.
- Sauvegardes avant et après création de la table. Restauration en quarantaine et standard, paramètres conservés, jeton brut absent de la copie, empreinte neutralisée à la reprise, rejet d'une colonne supplémentaire et source originale toujours valide.
- Studio à 320, 390, 768, 1024, 1280 et 1920 px, quatre modèles et quatre dispositions. Cinq styles de barre. Contrôles à −1, 0, 25, 50, 75, 100 et 120 %, départ égal ou supérieur à la cible, mesure inconnue, compteur animé, neuf événements, signature au premier plan, confettis et réduction ou désactivation des mouvements.
- Document transparent, authentification sans cookie, erreur 503, reprise sur la même URL, changement de modèle, image absente et arrêt sur 404. La première capture de célébration montrait une signature masquée. Après correction de l'ordre des calques, le scénario Edge complet a été rejoué avec une assertion de visibilité.
- Les captures ne constituent pas une mesure de performance ni une validation OBS. Le navigateur intercepte les requêtes. Les routes et la persistance sont éprouvées séparément par Python.

## Reproduction depuis la racine

Utiliser l'environnement de test du projet, OpenSSL pour la suite complète, Edge et un environnement Node où playwright-core est déjà disponible pour les captures. Aucune dépendance de production ajoutée.

```powershell
$env:STUDIO_CAPTURE = '1'
.\.venv\Scripts\python.exe -m pytest -q tests/test_streaming.py tests/test_admin_v2.py tests/test_ux_navigation.py
Remove-Item Env:STUDIO_CAPTURE
node docs/streaming-v1/phase1/browser.cjs
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short
```

Le mode de capture produit deux gabarits de test sans jeton CSRF dans .pytest_cache. Le script [browser.cjs](browser.cjs) réutilise les images locales de docs/ux-v2/assets et produit les captures ainsi que 24 images intermédiaires dans .pytest_cache/studio-frames. Le GIF est un encodage de ces images à cadence illustrative, avec regroupement des images identiques.
