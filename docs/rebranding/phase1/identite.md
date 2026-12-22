# Identité graphique de BSTracker

Les deux PNG fournis sont conservés sans modification dans [references/kit.png](references/kit.png) et [references/embleme.png](references/embleme.png). Le kit mesure 2 172 × 724 px et l’emblème 1 254 × 1 254 px. Ils restent hors de l’image Docker de l’application. Aucun champ EXIF ou XMP détecté.

## Ressources livrées

Fichiers servis depuis [app/static/brand](../../../app/static/brand). Les dérivés du kit utilisent un découpage et un redimensionnement locaux avec Sharp déjà disponible sur le poste, sans dépendance de production.

| Ressource | Dimensions | Octets | Usage |
| --- | --- | ---: | --- |
| [logo-96.webp](../../../app/static/brand/logo-96.webp) | 96 × 96 | 6 846 | Trophée du kit, navigation, PNG et OBS |
| [logo-192.webp](../../../app/static/brand/logo-192.webp) | 192 × 192 | 16 458 | Densités élevées |
| [logo-512.webp](../../../app/static/brand/logo-512.webp) | 512 × 512 | 60 316 | Logo principal transparent |
| [horizontal.webp](../../../app/static/brand/horizontal.webp) | 1 080 × 262 | 66 810 | Bandeau avec slogan pour les grands formats |
| [favicon.svg](../../../app/static/favicon.svg) | grille 32 × 32 | vectoriel | Coupe et couronne simplifiées pour l’onglet |
| [icon-32.png](../../../app/static/brand/icon-32.png) | 32 × 32 | 2 674 | Icône raster du kit |
| [icon-180.png](../../../app/static/brand/icon-180.png) | 180 × 180 | 53 270 | Raccourci mobile |
| [social.png](../../../app/static/brand/social.png) | 512 × 512 | 343 050 | Emblème rond fourni, réseaux sociaux et futur bot |
| [preview.jpg](../../../app/static/brand/preview.jpg) | 1 200 × 630 | 108 954 | Carte de lien sur fond volontairement opaque, sans domaine figé |
| [montserrat.woff2](../../../app/static/brand/montserrat.woff2) | variable latin | 37 956 | Nom de marque, graisse 700, graisse 600 disponible |

Le mot-symbole horizontal de navigation est [composé en HTML](../../../app/templates/wordmark.html). Le trophée décoratif accompagne le nom accessible du lien d’accueil. Sur mobile étroit, le nom reste disponible pour le lecteur d’écran. Le slogan reste lisible sur l’accueil et dans le pied de page. Le bandeau avec slogan deviendrait trop petit dans le rail. Montserrat provient de [Fontsource Variable 5.2.8](https://cdn.jsdelivr.net/npm/@fontsource-variable/montserrat@5.2.8/files/montserrat-latin-wght-normal.woff2), avec sa [licence OFL](../../../app/static/brand/Montserrat-OFL.txt). Le texte courant conserve la pile système. Aucun chargement de police externe.

Palette appliquée aux surfaces et à la marque, avec le fond `#111318`, les panneaux `#1F232B`, les actions `#F6C344`, les initiales `#FFD700` et le lettrage blanc. Les accents métier et les choix de couleur des streamers sont préservés.

Les deux sources et tous les dérivés PNG et WebP ont des pixels totalement transparents et totalement opaques (alpha de 0 à 255). Contrôle visuel des contours, du texte et du placement sur fond sombre, dans le bandeau, dans la navigation, sur la carte de bilan et sur la source transparente. Le halo de l’emblème rond appartient à la référence fournie.

## Décision de publication

La [politique de Supercell relative aux contenus de fans](https://supercell.com/en/fan-content-policy/) encadre les marques, noms de domaine, créations proches des logos officiels, modifications de ressources et conditions d’exploitation. Le projet reste gratuit. Le pied de page affiche l’indépendance, l’absence d’affiliation et d’approbation ainsi qu’un lien vers le règlement. L’enregistrement du domaine et cet avertissement ne confèrent aucune autorisation.

Le crâne sur l’étoile du socle peut être confondu avec un emblème du jeu. Avant publication, faire vérifier séparément les droits sur les références, le nom, l’abréviation BS, le domaine, la signature et les usages réseaux sociaux. Obtenir toute autorisation écrite requise ou retenir une identité distincte. Le logo choisi reste en place dans cette version locale. Une substitution future doit aussi couvrir le bandeau, les icônes sociales, les caches et l’aperçu de lien.

### Variante de comparaison

[Proposition sans crâne ni étoile](variante.webp), 720 × 720, générée avec l’outil imagegen intégré puis optimisée en WebP. Elle reste hors de l’application et nécessite elle aussi une validation. Voici le texte de génération conservé à l’identique.

> Créer une proposition de logo indépendant BSTracker sur vrai fond transparent pour un service gratuit de statistiques de jeu. Image 1 kit de marque et image 2 icône ronde servent de références visuelles uniquement. Un seul emblème carré, détaché sans cadre, avec silhouette de trophée doré couronné, lettres « BS » en or et « TRACKER » en blanc très lisibles inclinées vers la droite en deux lignes, noir profond, formes vectorielles nettes, barre d'histogramme et petite flèche ascendante. Socle lisse et simple avec trois barres de graphique noires au centre. Aucun crâne, aucune étoile, aucun médaillon officiel, aucune marque tierce, aucun cercle, aucun texte supplémentaire. Marge transparente de 5 % sur les quatre côtés.
