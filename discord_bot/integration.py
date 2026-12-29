"""Exécuté par tests/test_discord_api.py avec un serveur éphémère local."""

import asyncio
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import aiohttp
from bstracker.commands import Bot
from bstracker.guilds import Policy
from bstracker.provider import InternalAPI
from bstracker.service import Service
from PIL import Image


async def run(port, folder):
    folder.mkdir(exist_ok=True, parents=True)
    async with aiohttp.ClientSession(auto_decompress=False, cookie_jar=aiohttp.DummyCookieJar()) as session:
        api = InternalAPI(session, f"http://127.0.0.1:{port}", os.environ["DISCORD_INTEGRATION_KEY"])
        store = Mock()
        store.read.return_value = Policy(guild=1, channels=[2], public=True)
        async with Bot(Service(api), "https://bstracker.fr", store=store, public_mode=True) as bot:
            create = bot.renderer.create
            async def checked_render(query, data, page):
                if query.command == "profil-complet":
                    assert [row.outcome for row in data.recent[::2]] == ["draw", "defeat", "unknown"]
                    assert data.results.winrate == 100 * data.results.wins / data.results.decisive
                return await create(query, data, page, demo=True)

            bot.renderer.create = checked_render
            for i, command in enumerate(bot.tree.get_commands()):
                name = command.name
                if name == "config":
                    continue
                args = {
                    "aide": (),
                    "club": ("2CLUB",),
                    "classement": ("2CLUB",),
                    "comparer": ("2ABC123", "AUTRE"),
                    "progression": ("2ABC123", "all"),
                    "historique": ("2ABC123", 640),
                }.get(name, ("2ABC123",))
                obj = Mock(guild_id=1, channel_id=2)
                obj.user.id = i + 1
                obj.response.defer = AsyncMock()
                obj.edit_original_response = AsyncMock()
                obj.followup.send = AsyncMock()
                obj.delete_original_response = AsyncMock()
                await command.callback(obj, *args)
                if name == "aide":
                    assert obj.edit_original_response.called
                    continue
                assert obj.followup.send.called, name
                reply = obj.followup.send.await_args.kwargs
                assert not reply["ephemeral"] and reply["embed"].url.startswith("https://bstracker.fr")
                if name == "historique":
                    assert "640/640" in reply["embed"].footer.text
                files = reply.get("files", [])
                for n, file in enumerate(files, 1):
                    suffix = f"-{n}" if len(files) > 1 else ""
                    path = folder / f"{name}{suffix}.png"
                    path.write_bytes(file.fp.getvalue())
                    with Image.open(path) as image:
                        assert image.size == (1080, 1080)
                        image.verify()


if __name__ == "__main__":
    asyncio.run(run(int(sys.argv[1]), Path(sys.argv[2])))
