import argparse
import contextlib
import asyncio
import json
from pathlib import Path

import aiohttp

from .cards import Renderer
from .commands import Bot
from .config import Settings
from .demo import Demo
from .models import SCHEMAS
from .provider import InternalAPI
from .render import NAMES, pages, render
from .service import Query, Service, UserError


async def preview(command, tags, page, period, sort, output):
    query = Query.parse(command, tags, period, sort)
    data = await Service(Demo()).execute(1, 1, query, page if command == "historique" else 1)
    if not 1 <= page <= pages(data):
        raise UserError("Page hors limites.")
    embed = render(command, data, "https://bstracker.fr", page - 1, demo=True)
    if output and command not in ("historique", "aide"):
        renderer = Renderer()
        try:
            images = await renderer.create(query, data, page-1, demo=True)
            output.mkdir(parents=True, exist_ok=True)
            for i, image in enumerate(images, 1):
                suffix = f"-{i}" if len(images) > 1 else ""
                (output / f"{command}{suffix}.png").write_bytes(image)
        finally:
            renderer.close()
    print(json.dumps(embed.to_dict(), ensure_ascii=False, indent=2))


async def heartbeat(bot, api):
    while True:
        marker = Path("/tmp/bstracker-ready")
        if bot.is_ready() and await api.ready():
            marker.touch()
        else:
            marker.unlink(missing_ok=True)
        await asyncio.sleep(10)


async def monitor(bot):
    while True:
        await asyncio.sleep(60)
        bot.report()


async def connect(settings):
    async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar(), auto_decompress=False) as session:
        api = InternalAPI(session, settings.origin, settings.api_token)
        if not await api.ready():
            raise RuntimeError("API indisponible")
        async with Bot(Service(api), settings.site, settings.guild, allowed=settings.allowed,
                       public_mode=settings.public_mode, blocked=settings.blocked) as bot:
            tasks = [asyncio.create_task(monitor(bot))]
            if settings.origin == "http://app:8000":
                tasks.append(asyncio.create_task(heartbeat(bot, api)))
            try:
                await bot.start(settings.discord_token)
            finally:
                for task in tasks:
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task


def main():
    parser = argparse.ArgumentParser(description="BSTracker Discord")
    modes = parser.add_subparsers(dest="action", required=True)
    demo = modes.add_parser("preview", help="Aperçu JSON fictif sans connexion")
    demo.add_argument("command", choices=NAMES)
    demo.add_argument("tags", nargs="*")
    demo.add_argument("--page", type=int, default=1)
    demo.add_argument("--period", choices=("7", "30", "90", "all"), default="7")
    demo.add_argument("--sort", choices=("trophees", "progression", "parties", "taux"), default="trophees")
    demo.add_argument("--png", type=Path, help="Dossier de sortie des PNG fictifs")
    schema = modes.add_parser("schema", help="Contrat JSON local de la réponse HTTP")
    schema.add_argument("command", choices=SCHEMAS)
    modes.add_parser("connect", help="Connexion réelle réservée à la mise en service")
    args = parser.parse_args()
    if args.action == "schema":
        print(json.dumps(SCHEMAS[args.command].model_json_schema(), ensure_ascii=False, indent=2))
    elif args.action == "preview":
        try:
            asyncio.run(preview(args.command, args.tags, args.page, args.period, args.sort, args.png))
        except UserError as exc:
            parser.error(str(exc))
    else:
        try:
            asyncio.run(connect(Settings.load()))
        except Exception:
            parser.exit(1, "Connexion impossible. Vérifier la configuration et les services.\n")


if __name__ == "__main__":
    main()
