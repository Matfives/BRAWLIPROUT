"""Adaptateur Discord. Les vues ne conservent ni résultats ni embeds."""

import asyncio
from io import BytesIO
from typing import Literal

import discord
from discord import app_commands

from .cards import Renderer
from .guilds import GuildStore, register_config
from .render import error, pages, render
from .service import Query, Service, UserError

NO_MENTIONS = discord.AllowedMentions.none()


class Pager(discord.ui.View):
    def __init__(self, bot, query, guild, owner, page, count, public):
        super().__init__(timeout=120)
        self.bot = bot
        self.query = query
        self.guild = guild
        self.owner = owner
        self.public = public
        self.page = page
        self.previous.disabled = page == 0
        self.next_page.disabled = page + 1 >= count
        self.lock = asyncio.Lock()

    async def interaction_check(self, interaction):
        if interaction.guild_id == self.guild and interaction.user.id == self.owner:
            return True
        await interaction.response.send_message(
            "Lance ta propre commande pour naviguer.", ephemeral=True, allowed_mentions=NO_MENTIONS)
        return False

    async def move(self, interaction, offset):
        await interaction.response.defer()
        async with self.lock:
            if not self.is_finished():
                await self.bot.display(interaction, self.query, self.page + offset, public=self.public, click=True)
                self.stop()

    @discord.ui.button(label="Précédent", style=discord.ButtonStyle.secondary)
    async def previous(self, interaction, button):
        await self.move(interaction, -1)

    @discord.ui.button(label="Suivant", style=discord.ButtonStyle.primary)
    async def next_page(self, interaction, button):
        await self.move(interaction, 1)


class Bot(discord.Client):
    def __init__(self, service: Service, site: str, guild=None, store=None, allowed=()):
        super().__init__(intents=discord.Intents.none(), allowed_mentions=NO_MENTIONS,
                         max_messages=None)
        self.service = service
        self.store = store or GuildStore()
        self.stopping = False
        self.renderer = Renderer()
        self.site = site
        self.guild = guild
        self.allowed = allowed
        self.tree = app_commands.CommandTree(self, allowed_contexts=app_commands.AppCommandContext(
            guild=True, dm_channel=False, private_channel=False))
        self.register()
        register_config(self)

    async def close(self):
        self.stopping = True
        self.renderer.close()
        await super().close()

    async def setup_hook(self):
        # Aucune publication globale automatique.
        for server in ((self.guild,) if self.guild else self.allowed):
            target = discord.Object(id=server)
            self.tree.copy_global_to(guild=target)
            await self.tree.sync(guild=target)

    def permits(self, guild):
        return bool(guild and (guild == self.guild if self.guild else not self.allowed or guild in self.allowed))

    def policy(self, interaction):
        guild = interaction.guild_id
        if not self.permits(guild):
            raise UserError("Commande indisponible ici.")
        return self.store.read(guild)

    async def run_query(self, interaction, command, *args, private=False, period="7", sort="trophees", page=1):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            public = False
            if not self.permits(interaction.guild_id):
                raise UserError("Commande indisponible ici.")
            if command != "aide":
                policy = self.policy(interaction)
                public = policy.allows_public(interaction.channel_id, private)
                if command in {"classement", "club"} and args == (None,):
                    if not policy.club:
                        raise UserError("Indique le tag du club ou associe-le avec /config club.")
                    args = (policy.club,)
            query = Query.parse(command, args, period, sort)
        except UserError as exc:
            await interaction.edit_original_response(embed=error(str(exc)), allowed_mentions=NO_MENTIONS)
            return
        if public:
            await interaction.edit_original_response(content="Préparation du rapport…", allowed_mentions=NO_MENTIONS)
        await self.display(interaction, query, page-1, public=public)

    async def display(self, interaction, query, page, *, public, click=False):
        guild, user = interaction.guild_id, interaction.user.id
        view = None
        try:
            def check_permissions():
                if self.stopping or self.is_closed():
                    raise UserError("Bot arrêté.")
                perms = interaction.app_permissions
                if not (perms.view_channel and perms.send_messages and perms.embed_links
                        and (query.command in ("aide", "historique") or perms.attach_files)):
                    raise UserError("Permissions du bot insuffisantes.")

            check_permissions()
            if query.command != "aide":
                allowed = self.policy(interaction).allows_public(interaction.channel_id, not public)
                if public and not allowed:
                    raise UserError("La visibilité du salon a changé. Relance la commande.")
            index = page + 1 if query.command == "historique" else 1
            data = await self.service.execute(guild, user, query, index)
            count = pages(data)
            page = min(max(0, page), count - 1)
            embed = render(query.command, data, self.site, page)
            images = []
            if query.command not in ("aide", "historique"):
                if self.policy(interaction).allows_public(interaction.channel_id, not public) != public:
                    raise UserError("La visibilité du salon a changé.")
                images = await self.renderer.create(query, data, page)
                # Courte fenêtre de rendu. Refuser toute modification ou tout retrait.
                if data != await self.service.execute(guild, user, query, index, recheck=True):
                    raise UserError("Données mises à jour. Relance la commande.")
            if query.command != "aide":
                if self.policy(interaction).allows_public(interaction.channel_id, not public) != public:
                    raise UserError("La visibilité du salon a changé.")
            check_permissions()
            if count > 1:
                view = Pager(self, query, guild, user, page, count, public)
        except UserError as exc:
            if self.stopping or self.is_closed():
                return
            if public and click:
                await interaction.edit_original_response(
                    embed=error("Affichage interrompu."), attachments=[], view=None, allowed_mentions=NO_MENTIONS)
                await interaction.followup.send(embed=error(str(exc)), ephemeral=True, allowed_mentions=NO_MENTIONS)
            else:
                await interaction.edit_original_response(
                    content=None, embed=error(str(exc)), attachments=[], view=None, allowed_mentions=NO_MENTIONS)
            return
        files = [discord.File(BytesIO(blob), filename=f"bstracker-{query.command}-{i}.png")
                 for i, blob in enumerate(images, 1)]
        kwargs = dict(embed=embed, view=view, allowed_mentions=NO_MENTIONS)
        if public and not click:
            # La première réponse différée reste privée. Seul l'envoi suivant est public.
            if view is None:
                kwargs.pop("view")
            if files:
                kwargs["files"] = files
            await interaction.followup.send(ephemeral=False, wait=True, **kwargs)
            await interaction.delete_original_response()
        else:
            await interaction.edit_original_response(attachments=files, **kwargs)

    def register(self):
        @self.tree.command(description="Installation, commandes, confidentialité et exemples de tags.")
        async def aide(interaction: discord.Interaction):
            await self.run_query(interaction, "aide")

        def tagged(name, description):
            @self.tree.command(name=name, description=description)
            @app_commands.describe(tag="Tag du joueur avec ou sans #", prive="Visible uniquement par toi")
            async def command(interaction: discord.Interaction, tag: str, prive: bool = False):
                await self.run_query(interaction, name, tag, private=prive)

        tagged("profil", "Partager la carte d’identité d’un joueur.")
        tagged("profil-complet", "Obtenir cinq cartes depuis le début du suivi.")
        tagged("stats", "Lire le bilan des sept derniers jours.")
        tagged("ranked", "Consulter le rang, l’ELO et le bilan classé.")
        tagged("recap", "Résumer la dernière semaine terminée à trophées.")

        @self.tree.command(description="Parcourir les parties archivées par pages de cinq.")
        async def historique(interaction: discord.Interaction, tag: str,
                             page: app_commands.Range[int, 1, 1000000] = 1, prive: bool = False):
            await self.run_query(interaction, "historique", tag, private=prive, page=page)

        @self.tree.command(description="Afficher les courbes des trophées et de l’ELO.")
        @app_commands.choices(periode=[app_commands.Choice(name=title, value=value) for title, value in
                                      [("7 jours", "7"), ("30 jours", "30"), ("90 jours", "90"),
                                       ("Tout le suivi", "all")]])
        async def progression(interaction: discord.Interaction, tag: str, periode: str = "7", prive: bool = False):
            await self.run_query(interaction, "progression", tag, private=prive, period=periode)

        @self.tree.command(description="Classer les brawlers selon le critère choisi.")
        async def brawlers(interaction: discord.Interaction, tag: str,
                           tri: Literal["trophees", "progression", "parties", "taux"] = "trophees",
                           prive: bool = False):
            await self.run_query(interaction, "brawlers", tag, private=prive, sort=tri)

        @self.tree.command(description="Voir le club indiqué ou celui du serveur.")
        async def club(interaction: discord.Interaction, tag: str | None = None, prive: bool = False):
            await self.run_query(interaction, "club", tag, private=prive)

        @self.tree.command(description="Classer les membres visibles du club indiqué ou de celui du serveur.")
        async def classement(interaction: discord.Interaction, tag_club: str | None = None, prive: bool = False):
            await self.run_query(interaction, "classement", tag_club, private=prive)

        @self.tree.command(description="Comparer les profils de deux joueurs.")
        async def comparer(interaction: discord.Interaction, tag1: str, tag2: str, prive: bool = False):
            await self.run_query(interaction, "comparer", tag1, tag2, private=prive)
