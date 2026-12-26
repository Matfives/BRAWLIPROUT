# Validation et performances locales

## Résultats

- **43 tests ciblés réussis** sur le SEO, la marque, l’accueil, la navigation, le tableau de bord et les bilans. Les [13 cas SEO](../../../tests/test_seo.py) incluent les deux domaines, le rendu historique et UX V2, les métadonnées, les liens, l’activation ou l’absence de sitemap, les pages sensibles et la revalidation du cache.
- **Suite complète sous Windows, 762 réussis, 0 échec, 4 ignorés et 1 avertissement, en 263,29 secondes**. Les deux tests de liens symboliques sont indisponibles sur ce poste et les deux tests des groupes ou de LoadCredential nécessitent Linux avec systemd. Avertissement de dépréciation httpx dans TestClient. Les tests de comptes, codes, contrôles d’accès et sauvegardes exécutables localement sont compris dans cette suite.
- Validation XML par ElementTree avec espace de noms, correspondance exacte des huit adresses, réponse 200 sans redirection et canonique individuelle vérifiée avec TestClient. Tests négatifs sur les domaines, la désactivation, les paramètres, les erreurs, les sessions et les routes internes. Aucun appel au transport Supercell simulé pour le catalogue ou le sitemap.
- Analyse du HTML rendu, décodage de chaque bloc JSON-LD par le parseur JSON Python, contrôle des types, positions, noms, URLs et relations, du titre unique, de la description, du H1 et des niveaux suivants. Aucune validation Google distante.
- **3 tests Node réussis** sur les protections du script d’audience. Les tests navigateur ont aussi validé les deux origines simulées, la lecture Bearer de même origine sans cookie et le repli sans logo. Les 18 PNG téléchargés concordent avec les aperçus à 1 080 × 1 080. Le scénario Streaming avec TestClient vérifie le démarrage, la supervision et la coupure générale, dont le refus 403 attendu. Pas d’ouverture du Studio réel.
- **48 rendus finaux** dans Edge sur 320, 390, 768, 1 024, 1 280 et 1 920 px. Aucun débordement horizontal du document, aucune erreur JavaScript ou image sans attribut alt. Lien d’évitement en première tabulation, ouverture par Ctrl K et fermeture par Échap sur chaque page. Maximum observé de la somme des déplacements initiaux hors interaction, 0,00040. Les captures limitées au [guide](guide.png) et aux [clubs](clubs.png) illustrent le résultat.

## Mesures comparées

Edge local avec Playwright Core existant, fenêtres de hauteur 840 px, animation réduite, HTML de TestClient sous hôte configuré, ressources locales interceptées, sans trafic Internet ni données réelles. Somme des octets uniques lus à froid à 1 280 px, document compris. Retour à LF pour les fichiers HTML temporaires de la référence Windows. Le nombre de mots mesure le texte du contenu principal séparé par espaces.

| Page | Fichiers avant → après | Octets avant → après | Écart | Mots avant → après |
| --- | --- | --- | --- | --- |
| Accueil | 13 → 12 | 186 851 → 188 032 | +0,6 % | 132 → 194 |
| Clubs | 11 → 9 | 164 124 → 138 176 | −15,8 % | 45 → 142 |
| Bilans | 12 → 9 | 171 710 → 140 282 | −18,3 % | 35 → 149 |
| Cinq guides | 8 chacun | 137 613 à 137 740 | Création | 175 à 187 |

Le contenu et les métadonnées ajoutent 1 181 octets nets à l’accueil malgré une requête en moins. Les guides ne chargent que le JavaScript commun de navigation. Les formulaires publics évitent la feuille métier lourde et les scripts inutiles. Le code des bilans PNG reste chargé pour les données disponibles. Aucun fichier de police ou d’image supplémentaire. Montserrat locale pèse 37 956 octets. Les trois portraits du premier écran totalisent 44 038 octets avec dimensions réservées. Les images du premier écran restent immédiates. Le chargement différé existant des listes est préservé. Le visuel social n’est pas téléchargé par le navigateur lors de ces mesures.

Les fichiers de marque statiques sans requête peuvent être réutilisés pendant une journée. Test de validation ETag avec réponse 304. Changer de nom d’asset en cas de remplacement immédiat nécessaire. Les données privées restent hors cache partagé. Contrastes calculés à partir des couleurs CSS, 9,6 pour 1 pour les liens or sur panneau, 7,2 pour 1 pour le texte secondaire, 9,8 pour 1 pour le texte du guide sur son fond clair et 10,7 pour 1 pour le bouton sombre sur or. Ce contrôle par échantillon ne constitue pas un audit exhaustif d’accessibilité.

## Reproduction

Depuis la racine, avec le venv du projet, les outils de test existants et Edge. Pour les contrôles de sauvegarde sur ce poste, OpenSSL doit être dans PATH et le compte doit pouvoir créer des liens physiques dans ses dossiers temporaires. Playwright Core doit être résolu par Node. Aucun ajout aux dépendances de production.

```powershell
$env:PYTHONPATH="tests;."
$env:PYTHONUTF8="1"
$env:STUDIO_CAPTURE="1"
$env:WEEKLY_PREVIEW="1"
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests
.\.venv\Scripts\python.exe -m pytest -q docs/rebranding/phase2/audit.py
node docs/rebranding/phase2/browser.cjs
node --test tests/test_analytics_script.cjs
node tests/brand-browser.cjs
node tests/weekly-browser.cjs
node docs/streaming-v1/phase3/live_ui.cjs
```

[audit.py](audit.py) produit uniquement les entrées anonymes dans le cache de test. [browser.cjs](browser.cjs) intercepte les ressources et mesure les tailles locales. La référence a été relevée avant modification avec le même principe. La somme des déplacements est observée peu après le chargement des polices. Elle ne représente pas un Core Web Vital de terrain.

Aucun essai de DNS, de certificats publics, de serveur OVH, de crawl Google, de Google Search Console, de carte Discord réelle, d’email réel ou de téléphone physique. Aucune mesure de latence réseau, de compression, d’INP ou de LCP en production. Pas de nouvel essai du logiciel OBS pendant cette phase. Le contrôle des anciens liens utilise des sources navigateur et des jetons fictifs. Linux, Docker et le proxy de coexistence restent à confirmer en recette.
