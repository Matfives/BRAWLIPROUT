import argparse
import asyncio
import json

import aiohttp

from .commands import Bot
from .config import Settings
from .demo import Demo
from .models import SCHEMAS
from .provider import InternalAPI
from .render import NAMES, pages, render
from .service import Query, Service, UserError


async def preview(command, tags, page):
    query = Query.parse(command, tags)
    data = await Service(Demo()).execute(1, 1, query)
    if not 1 <= page <= pages(data):
        raise UserError("Page hors limites.")
    embed = render(command, data, "https://bstracker.fr", page - 1, demo=True)
    print(json.dumps(embed.to_dict(), ensure_ascii=False, indent=2))


async def connect(settings):
    async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar(), auto_decompress=False) as session:
        api = InternalAPI(session, settings.origin, settings.api_token)
        async with Bot(Service(api), settings.site, settings.guild) as bot:
            await bot.start(settings.discord_token)


def main():
    parser = argparse.ArgumentParser(description="BSTracker Discord")
    modes = parser.add_subparsers(dest="action", required=True)
    demo = modes.add_parser("preview", help="Aperçu JSON fictif sans connexion")
    demo.add_argument("command", choices=NAMES)
    demo.add_argument("tags", nargs="*")
    demo.add_argument("--page", type=int, default=1)
    schema = modes.add_parser("schema", help="Contrat JSON local de la réponse HTTP")
    schema.add_argument("command", choices=SCHEMAS)
    modes.add_parser("connect", help="Connexion réelle réservée à la mise en service")
    args = parser.parse_args()
    if args.action == "schema":
        print(json.dumps(SCHEMAS[args.command].model_json_schema(), ensure_ascii=False, indent=2))
    elif args.action == "preview":
        try:
            asyncio.run(preview(args.command, args.tags, args.page))
        except UserError as exc:
            parser.error(str(exc))
    else:
        try:
            asyncio.run(connect(Settings.load()))
        except Exception:
            parser.exit(1, "Connexion impossible. Vérifier la configuration et les services.\n")


if __name__ == "__main__":
    main()
