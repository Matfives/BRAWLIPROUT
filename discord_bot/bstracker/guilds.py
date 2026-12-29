"""Configuration stricte par serveur, pour un unique processus écrivain."""

import os
from pathlib import Path
from typing import Annotated, Literal

import discord
from discord import app_commands
from pydantic import Field, ValidationError

from .models import Model
from .service import Failure, Saturated, UserError, normalize

Snowflake = Annotated[int, Field(gt=0, lt=2**64)]


class Policy(Model):
    guild: Snowflake
    channels: list[Snowflake] = Field(max_length=25)
    public: bool
    club: Annotated[str, Field(pattern=r"^#[A-Z0-9]{2,15}$")] | None = None

    def summary(self):
        channels = ", ".join(f"<#{i}>" for i in self.channels) or "aucun"
        mode = "publiques" if self.public else "privées"
        return (f"**Salons autorisés** · {channels}\n**Réponses** · {mode}\n"
                f"**Club** · {self.club or 'aucun'}\nUtilise /config ajouter pour autoriser un salon.")

    def allows_public(self, channel, private):
        if channel not in self.channels:
            if not self.channels:
                raise UserError("Aucun salon autorisé. Un responsable peut utiliser /config ajouter.")
            names = ", ".join(f"<#{i}>" for i in self.channels)
            raise UserError(f"Utilise BSTracker dans ces salons · {names}")
        return self.public and not private


class GuildStore:
    capacity = 1000

    def __init__(self, path=None):
        self.root = Path(path or os.getenv("BSTRACKER_GUILDS", "./guilds"))

    def path(self, guild):
        if type(guild) is not int or not 0 < guild < 2**64:
            raise UserError("Serveur invalide.")
        return self.root / f"{guild}.json"

    def read(self, guild):
        path = self.path(guild)
        try:
            with path.open("rb") as file:
                data = file.read(4097)
            config = Policy.model_validate_json(data)
            if config.guild != guild or len(data) > 4096 or len(set(config.channels)) != len(config.channels):
                raise ValueError
            return config
        except FileNotFoundError:
            return Policy(guild=guild, channels=[], public=True)
        except (OSError, ValueError):
            raise Failure("Configuration inaccessible ou invalide. Vérifie /config reinitialiser.") from None

    def change(self, guild, action, value=None):
        path = self.path(guild)
        try:
            if action == "reinitialiser":
                path.unlink(missing_ok=True)
                return "Configuration supprimée. Les commandes statistiques sont fermées."
            config = self.read(guild)
            if action == "voir":
                return config.summary()
            if action == "ajouter":
                if value not in config.channels:
                    config.channels.append(value)
            elif action == "retirer":
                config.channels = [c for c in config.channels if c != value]
            elif action == "club":
                config.club = normalize(value, True) if value else None
            elif action == "visibilite" and value in ("publique", "privee"):
                config.public = value == "publique"
            else:
                raise UserError("Réglage inconnu.")
            config = Policy.model_validate(config.model_dump())
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            # Processus unique, aucune suspension entre le comptage et le remplacement.
            if not path.exists():
                with os.scandir(self.root) as entries:
                    if sum(1 for _ in entries) >= self.capacity:
                        raise Saturated("Stockage complet. Impossible de créer une configuration.")
            temp = self.root / ".config.tmp"
            temp.write_text(config.model_dump_json(), encoding="utf-8")
            temp.replace(path)
            return config.summary()
        except OSError:
            raise Failure("Stockage indisponible.") from None
        except ValidationError:
            raise UserError("Enregistrement impossible. Vérifie le stockage et la limite de 25 salons.") from None


def register_config(bot):
    group = app_commands.Group(name="config", description="Gérer BSTracker pour ce serveur",
                               guild_only=True, default_permissions=discord.Permissions(manage_guild=True))

    async def perform(interaction, action, value=None):
        try:
            guild = interaction.guild_id
            if (not bot.permits(guild) or not interaction.permissions.manage_guild):
                raise UserError("La permission Gérer le serveur est nécessaire.")
            if action in ("ajouter", "retirer"):
                if value.guild_id != guild or value.type != discord.ChannelType.text:
                    raise UserError("Choisis un salon textuel de ce serveur.")
                value = value.id
            message = bot.store.change(guild, action, value)
        except UserError as exc:
            bot.record(exc)
            message = str(exc)
        await interaction.response.send_message(message, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @group.command(description="Voir les salons, le club et la visibilité.")
    async def voir(interaction: discord.Interaction):
        await perform(interaction, "voir")

    @group.command(description="Autoriser les statistiques dans un salon textuel.")
    async def ajouter(interaction: discord.Interaction, salon: app_commands.AppCommandChannel):
        await perform(interaction, "ajouter", salon)

    @group.command(description="Retirer un salon de la liste.")
    async def retirer(interaction: discord.Interaction, salon: app_commands.AppCommandChannel):
        await perform(interaction, "retirer", salon)

    @group.command(description="Choisir la visibilité des statistiques par défaut.")
    async def visibilite(interaction: discord.Interaction, mode: Literal["publique", "privee"]):
        await perform(interaction, "visibilite", mode)

    @group.command(description="Associer un club ou laisser le champ vide pour le dissocier.")
    async def club(interaction: discord.Interaction, tag: str | None = None):
        await perform(interaction, "club", tag)

    @group.command(description="Supprimer la configuration du serveur et fermer les salons.")
    async def reinitialiser(interaction: discord.Interaction, confirmer: bool):
        if confirmer:
            await perform(interaction, "reinitialiser")
        else:
            await interaction.response.send_message("Aucune modification.", ephemeral=True)

    bot.tree.add_command(group)
