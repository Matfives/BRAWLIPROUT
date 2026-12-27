"""Adaptateur Discord. Les vues ne conservent ni résultats ni embeds."""

import asyncio

import discord
from discord import app_commands

from .render import error, pages, render
from .service import Query, Service, UserError

NO_MENTIONS = discord.AllowedMentions.none()


class Pager(discord.ui.View):
    def __init__(self, bot, query, guild, owner, page, count):
        super().__init__(timeout=120)
        self.bot = bot
        self.query = query
        self.guild = guild
        self.owner = owner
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
                await self.bot.display(interaction, self.query, self.page + offset)
                self.stop()

    @discord.ui.button(label="Précédent", style=discord.ButtonStyle.secondary)
    async def previous(self, interaction, button):
        await self.move(interaction, -1)

    @discord.ui.button(label="Suivant", style=discord.ButtonStyle.primary)
    async def next_page(self, interaction, button):
        await self.move(interaction, 1)


class Bot(discord.Client):
    def __init__(self, service: Service, site: str, guild=None):
        super().__init__(intents=discord.Intents.none(), allowed_mentions=NO_MENTIONS,
                         max_messages=None)
        self.service = service
        self.site = site
        self.guild = guild
        self.tree = app_commands.CommandTree(self, allowed_contexts=app_commands.AppCommandContext(
            guild=True, dm_channel=False, private_channel=False))
        self.register()

    async def setup_hook(self):
        # Aucune publication globale automatique.
        if self.guild:
            target = discord.Object(id=self.guild)
            self.tree.copy_global_to(guild=target)
            await self.tree.sync(guild=target)

    async def run_query(self, interaction, command, *args):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            query = Query.parse(command, args)
        except UserError as exc:
            await interaction.edit_original_response(embed=error(str(exc)), allowed_mentions=NO_MENTIONS)
            return
        await self.display(interaction, query)

    async def display(self, interaction, query, page=0):
        guild, user = interaction.guild_id, interaction.user.id
        view = None
        try:
            if not guild or (self.guild and self.guild != guild):
                raise UserError("Commande indisponible ici.")
            data = await self.service.execute(guild, user, query)
            count = pages(data)
            page = min(max(0, page), count - 1)
            embed = render(query.command, data, self.site, page)
            if count > 1:
                view = Pager(self, query, guild, user, page, count)
        except UserError as exc:
            embed = error(str(exc))
        await interaction.edit_original_response(embed=embed, view=view, allowed_mentions=NO_MENTIONS)

    def register(self):
        @self.tree.command(description="Voir les commandes et des exemples de tags.")
        async def aide(interaction: discord.Interaction):
            await self.run_query(interaction, "aide")

        def tagged(name, description):
            hint = "Tag du club avec ou sans #" if name == "club" else "Tag du joueur avec ou sans #"

            @self.tree.command(name=name, description=description)
            @app_commands.describe(tag=hint)
            async def command(interaction: discord.Interaction, tag: str):
                await self.run_query(interaction, name, tag)

        tagged("profil", "Consulter les trophées et le club d’un joueur.")
        tagged("stats", "Lire le bilan des sept derniers jours.")
        tagged("ranked", "Consulter le rang, l’ELO et le bilan classé.")
        tagged("historique", "Parcourir les 25 dernières parties archivées.")
        tagged("recap", "Résumer la dernière semaine terminée à trophées.")
        tagged("club", "Consulter les statistiques d’un club.")

        @self.tree.command(description="Classer les membres visibles par trophées.")
        @app_commands.describe(tag_club="Tag du club avec ou sans #")
        async def classement(interaction: discord.Interaction, tag_club: str):
            await self.run_query(interaction, "classement", tag_club)

        @self.tree.command(description="Comparer les profils de deux joueurs.")
        @app_commands.describe(tag1="Premier joueur", tag2="Second joueur")
        async def comparer(interaction: discord.Interaction, tag1: str, tag2: str):
            await self.run_query(interaction, "comparer", tag1, tag2)
