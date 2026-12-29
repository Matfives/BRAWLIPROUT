"""Présentation française commune aux interactions et aux aperçus locaux."""

from datetime import timedelta
from zoneinfo import ZoneInfo

import discord

from .models import Board, Club, Comparison, History, Profile, Ranked, Recap, Stats

PARIS = ZoneInfo("Europe/Paris")
GOLD = 0xE9B949
BLACK = 0x181818
NA = "—"
PAGE_SIZE = 5
NAMES = {
    "profil-complet": "Profil complet", "progression": "Progression", "brawlers": "Brawlers",
    "aide": "Commandes et exemples", "profil": "Profil", "stats": "7 derniers jours",
    "ranked": "Classé", "historique": "Dernières parties", "club": "Club",
    "classement": "Classement du club", "comparer": "Face à face", "recap": "Récap trophées",
}
OUTCOMES = {"victory": "Victoire", "defeat": "Défaite", "draw": "Égalité", "unknown": "Résultat inconnu"}


def label(value):
    if not value:
        return NA
    value = " ".join(value.split()).replace("<", "‹").replace(">", "›").replace("@", "＠")
    value = value.replace(".", "·").replace(":", "꞉")
    short = value[:36] + ("…" if len(value) > 36 else "")
    return "".join("\\" + c if c in "\\*_~`|[]()" else c for c in short) or NA


def number(value, signed=False):
    if value is None:
        return NA
    return format(value, "+," if signed else ",").replace(",", " ")


def stamp(moment):
    return moment.astimezone(PARIS).strftime("%d/%m/%Y à %Hh%M") if moment else NA


def rate(results):
    if results.winrate is None:
        return NA
    return f"{results.winrate:.1f} %".replace(".", ",")


def summary(results):
    if results is None:
        return "Bilan indisponible."
    if not results.total:
        return "Aucune partie archivée sur cette période."
    return (f"**Parties · {number(results.total)}** · Taux de victoire {rate(results)}\n"
            f"{number(results.wins)} V · {number(results.losses)} D · Égalités {number(results.draws)}"
            f" · Résultats inconnus {number(results.unknown)}")


def field(embed, name, value):
    embed.add_field(name=name, value=value, inline=False)


def error(message):
    return discord.Embed(title="BSTracker", description=message, colour=BLACK)


def pages(data):
    if isinstance(data, History):
        return max(1, (data.total + PAGE_SIZE - 1) // PAGE_SIZE)
    items = data.members if isinstance(data, Board) else []
    return max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)


def profile_lines(player):
    return (f"🏆 **{number(player.trophies)}** · Record {number(player.record)}\n"
            f"Niveau {number(player.level)} · Victoires 3c3 {number(player.victories_3v3)}\n"
            f"Club · {label(player.club)}")


def render(command, data, site, page=0, demo=False):
    count = pages(data)
    page = max(0, min(page, count - 1))
    start = PAGE_SIZE * page
    url = site
    title = NAMES[command]
    footer = "BSTracker · Projet indépendant, non affilié à Supercell"
    if data is not None and not isinstance(data, Comparison):
        title += f" · {label(data.name)} {data.tag}"
        url += ("/clubs/" if isinstance(data, (Board, Club)) else "/joueurs/") + data.tag[1:]
        footer = f"Relevé · {stamp(data.observed_at)} (Paris) · — indisponible"
    embed = discord.Embed(title=title, url=url, colour=GOLD)
    embed.set_author(name="⚫  BSTracker" + ("  |  DÉMO · DONNÉES FICTIVES" if demo else ""))
    if data is None:
        embed.description = "Tes statistiques Brawl Stars, gratuitement. Les tags acceptent le #."
        field(embed, "Joueur · exemple /profil 2ABC123",
              "`/profil` trophées et club\n`/stats` bilan sur 7 jours\n`/ranked` rang et ELO\n"
              "`/historique` dernières parties\n`/recap` semaine terminée")
        field(embed, "Communauté", "`/club 2CLUB` fiche du club\n`/classement 2CLUB` trophées des membres\n"
              "`/comparer 2ABC123 8XYZ456` duel de profils\n`/aide` ce guide")
        field(embed, "Rapports PNG", "`/profil-complet` depuis le début du suivi\n`/progression` 7, 30, 90 jours ou tout\n"
              "`/brawlers` quatre tris · taux dès 10 parties décisives")
        field(embed, "Installer et partager", "Au départ, aucun salon statistique. Avec **Gérer le serveur**, "
              "choisis `/config visibilite mode:privee` si besoin (public par défaut), puis "
              "`/config ajouter salon:#stats`. Associe ton club avec `/config club` et vérifie "
              "`/config voir`. Pour une réponse personnelle, utilise `prive:Vrai`.")
        field(embed, "Lecture", "V et D · victoires et défaites. Seules ces parties comptent pour le taux. "
              "Les archives peuvent être incomplètes. — indique une donnée indisponible.")
    elif command == "profil-complet":
        embed.description = ("Depuis le début du suivi · archives potentiellement incomplètes. "
                             "Consulte `/historique` pour parcourir les parties.")
    elif command == "progression":
        embed.url += "/trophees"
        embed.description = "Les courbes relient uniquement les relevés observés."
    elif command == "brawlers":
        embed.url += "/brawlers"
        embed.description = "Le classement par taux exige dix parties décisives."
    elif isinstance(data, Profile):
        embed.description = profile_lines(data)
    elif isinstance(data, Stats):
        embed.description = summary(data.results)
        field(embed, "Parties observées · Paris", f"{stamp(data.first)} → {stamp(data.last)}")
        field(embed, "Brawlers à trophées les plus joués", "\n".join(
            f"{label(p.name)} · {number(p.games)} parties" for p in data.picks) or NA)
        field(embed, "Meilleurs modes à trophées", "\n".join(
            f"{label(m.name)} · {rate(m.results)} sur {number(m.results.decisive)} décisives"
            for m in data.modes if m.results.decisive) or NA)
    elif isinstance(data, Ranked):
        embed.url += "/ranked"
        embed.description = f"**{label(data.rank)}** · {number(data.elo)} ELO"
        delta = (f"{number(data.elo_delta, True)} depuis le {stamp(data.since)} (Paris)"
                 if data.elo is not None and data.elo_delta is not None and data.since else NA)
        field(embed, "Évolution ELO", delta)
        field(embed, "Toutes les archives classées", summary(data.results))
    elif isinstance(data, History):
        if not data.battles:
            embed.description = "Aucune partie archivée."
        for battle in data.battles:
            result = OUTCOMES[battle.outcome]
            if battle.placement is not None:
                result += f" · place {number(battle.placement)}"
            field(embed, f"{stamp(battle.at)} · {result}",
                  f"{label(battle.mode)} · {label(battle.map)}\n"
                  f"{label(battle.brawler)} · {number(battle.delta, True)} 🏆")
    elif isinstance(data, Club):
        embed.description = (f"🏆 **{number(data.trophies)}** · {number(data.members)} membres\n"
                             f"Seuil · {number(data.required)} 🏆\n"
                             f"Évolution sur 7 jours · {number(data.delta_7d, True)} 🏆")
    elif isinstance(data, Board):
        ordered = sorted(data.members, key=lambda m: (m.trophies is None, -(m.trophies or 0), m.tag))
        embed.description = "\n".join(
            f"**{i}.** {label(m.name)} {m.tag} · {number(m.trophies)} 🏆"
            for i, m in enumerate(ordered[start:start + PAGE_SIZE], start + 1)
        ) or "Aucun membre visible."
    elif isinstance(data, Comparison):
        footer = "Relevés en heure de Paris · — indisponible"
        for p in data.players:
            field(embed, f"{label(p.name)} {p.tag}",
                  f"{profile_lines(p)}\n[Profil BSTracker]({site}/joueurs/{p.tag[1:]}) · {stamp(p.observed_at)}")
    elif isinstance(data, Recap):
        embed.url = f"{site}/recaps?tag={data.tag[1:]}&type_bilan=trophees&semaine={data.monday}"
        sunday = data.monday + timedelta(days=6)
        embed.description = f"Du {data.monday:%d/%m/%Y} au {sunday:%d/%m/%Y}\n{summary(data.results)}"
        field(embed, "Progression", f"{number(data.trophy_delta, True)} 🏆 · Série de victoires {number(data.streak)}")
        field(embed, "Brawler le plus joué", label(data.favorite))
    if ((command in {"stats", "ranked", "recap", "profil-complet", "progression"}
         and (not data.results or not data.results.total))
            or (isinstance(data, History) and not data.total)
            or (command == "brawlers" and not data.fighters)
            or (command == "profil" and data.trophies is None)):
        field(embed, "Archives limitées", f"[Active ton suivi sur BSTracker]({site}/joueurs/{data.tag[1:]}) "
              "pour constituer ton historique.")
    if count > 1:
        footer = f"Page {page + 1}/{count} · " + footer
    embed.set_footer(text=footer)
    return embed
