"""Conseils privés sur les seuls agrégats autorisés. Aucune persistance."""
from math import sqrt

PAGE_SIZE = 12


def volume(decisive):
    for limit, label in ((10, "Insuffisant"), (30, "Faible"), (100, "Modéré"), (300, "Bon volume")):
        if decisive < limit:
            return label
    return "Volume important"


def wilson(result):
    n = result.decisive
    if not n:
        return 0., 100.
    p, z = result.victories / n, 1.96
    center = p + z*z / (2*n)
    margin = z * sqrt((p*(1-p) + z*z / (4*n)) / n)
    return tuple(max(0., min(100., 100 * x / (1 + z*z/n))) for x in (center-margin, center+margin))


def target(table, index):
    return f"&detail={table}&page={1 + index // PAGE_SIZE}#ligne-{index % PAGE_SIZE}"


def recommend(summary, period, warnings):
    cards = []
    total = summary["total"]
    tables = summary["tables"]

    def add(priority, category, title, action, why, n, metric, reference, limit, link, clear=False):
        confidence = "Exploratoire"
        if n < 10:
            confidence = "Insuffisante"
        elif clear and not warnings and n >= 30:
            confidence = "Modérée" if n < 100 else "Bonne"
        cards.append(dict(priority=priority, category=category, title=title, action=action,
                          why=why, decisive=n, metric=metric, reference=reference, period=period,
                          confidence=confidence, limit=limit, link=link))

    if total.decisive < 10:
        add(0, "Pour commencer", "Jouez ensemble", "Lancez une partie à deux ou trois dans la même équipe. "
            "Vérifie aussi la période et le type de partie.", "Il y a trop peu de résultats pour juger votre jeu.",
            total.decisive, f"{total.total} parties trouvées", "Au moins 10 victoires ou défaites au total",
            "Les parties jouées en solo ne comptent pas ici.", "#fiabilite")
    if warnings:
        add(1, "Suivi", "Vérifie les parties enregistrées",
            "Compare la dernière partie affichée avec votre dernier entraînement.", " ".join(warnings),
            total.decisive, f"{summary['corroborated']} parties sur {total.total} vues dans plusieurs journaux",
            "Deux journaux ou plus pour confirmer une partie",
            "Un trou peut aussi correspondre à une pause de jeu.", "#fiabilite")
    if total.decisive < 10:
        return cards

    # Au plus un point fort et un axe de travail par dimension, volume décroissant.
    for table, dimension in ((0, "Mode"), (1, "Carte")):
        candidates = {}
        for i, (name, record) in enumerate(tables[table][1]):
            if record.decisive < 10 or 40 <= record.winrate <= 60:
                continue
            strong = record.winrate > 60
            low, high = wilson(record)
            clear = record.decisive >= 30 and (low > 50 or high < 50)
            if strong in candidates and (candidates[strong][0] or not clear):
                continue
            candidates[strong] = clear, i, name, record, low, high
        for strong, (clear, i, name, record, low, high) in candidates.items():
            if table:
                name = name.rsplit(" · ", 1)[0]
            if strong:
                action = "Revoyez une victoire et repérez une décision à refaire ensemble."
            elif table:
                action = "Reprenez une défaite. Choisissez ensemble où vous retrouver sur la carte avant de rejouer."
            else:
                action = "Revoyez une défaite. Essayez de vous regrouper avant le prochain combat."
            add((5 if strong else 2) + (0 if clear else 5) - table, dimension + (
                " · Point fort possible" if strong else " · À travailler"), name, action,
                f"{record.victories} victoires et {record.defeats} défaites. "
                f"La fourchette estimée va de {low:.0f} à {high:.0f} % (Wilson à 95 %).",
                record.decisive, f"{record.winrate:.1f} % de victoires".replace(".", ","),
                "50 % = autant de victoires que de défaites",
                "Les adversaires changent. Une carte peut donner un résultat différent du mode entier.",
                target(table, i), clear)
            cards[-1]["place"] = (table, summary["artwork"][table][i])

    delta = summary["delta"]
    if delta is not None and abs(delta) >= 15:
        old, new = summary["previous"], summary["recent"]
        lo, hi = wilson(old)
        lo2, hi2 = wilson(new)
        clear = min(new.decisive, old.decisive) >= 30 and (lo2 > hi or hi2 < lo)
        add(3 if clear else 8, "Évolution", "Hausse à confirmer" if delta > 0 else "Baisse à vérifier",
            "Comparez un début de partie récent et un plus ancien. Qu’avez-vous changé ?",
            f"Le taux de victoire passe de {old.winrate:.1f} % à {new.winrate:.1f} %.".replace(".", ",", 2),
            old.decisive + new.decisive, f"{delta:+.1f} points".replace(".", ","),
            "Les deux groupes de parties de même taille", "Les cartes et les équipes peuvent changer.",
            "#progression", clear)

    for table in (3, 5):
        for i, (name, record) in enumerate(tables[table][1]):
            if record.total < 10 and set(name.split(" + ")) <= summary["current"]:
                add(9, "Jeu en équipe", name, "Faites trois parties ensemble en annonçant vos déplacements.",
                    "On vous a peu vus jouer ensemble.", record.decisive, f"{record.total} parties ensemble",
                    "10 parties communes", "Vous avez peut-être déjà joué ensemble ailleurs.", target(table, i))
                break

    for tag, pool in sorted(summary["pools"].items()):
        if tag not in summary["current"] or pool["total"] < 10:
            continue
        top = pool["top"]
        focused = top.total >= .8 * pool["total"]
        add(11 if focused else 12, "Brawlers", f"{tag} · {pool['name']}",
            "Testez une autre façon de jouer à l’entraînement." if focused else
            "Comparez deux parties avec des brawlers différents. Qu’est-ce qui aide l’équipe ?",
            f"{pool['count']} brawler(s) observé(s) pour ce joueur.", pool["decisive"],
            f"{top.total} choix sur {pool['total']} avec {pool['name']}",
            "Jeu concentré dès 8 choix sur 10 avec le même brawler",
            "La fréquence ne prouve pas la maîtrise. Certains choix manquent peut-être.", target(6, pool["index"]))
        cards[-1]["portrait"] = pool["ident"]
    if not cards:
        add(9, "Jeu en équipe", "Comparez deux parties", "Revoyez deux parties. À quels moments avez-vous réussi à rester ensemble ?",
            "Aucun écart net à relever dans les groupes observés.", total.decisive,
            f"{total.total} parties", "Modes et cartes avec au moins 10 résultats décisifs",
            "Une moyenne peut cacher de gros écarts.", "#detail")
    return sorted(cards, key=lambda card: card["priority"])
