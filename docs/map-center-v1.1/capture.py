"""Exécuter depuis la racine avec PYTHONPATH=. et Playwright."""
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

from app.map_center import cache_path, save_cache

out = Path(__file__).parent
with TemporaryDirectory() as tmp, sync_playwright() as pw:
    db = Path(tmp) / "fixture.sqlite3"
    os.environ["BRAWL_DB_PATH"] = str(db)
    os.environ["BRAWL_UMAMI_ENABLED"] = "0"
    from app.main import app

    client = TestClient(app)
    browser = pw.chromium.launch(channel=os.getenv("BROWSER_CHANNEL"))
    page = browser.new_page(timezone_id="Europe/Paris")
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))

    def serve(route):
        url = urlsplit(route.request.url)
        if url.hostname != "testserver":
            return route.abort()
        response = client.get(url.path)
        route.fulfill(status=response.status_code, body=response.content,
                      content_type=response.headers.get("content-type", "text/plain"))

    page.route("**/*", serve)
    page.goto("http://testserver/map-center")
    assert page.get_by_text("Aucune rotation reçue.").is_visible()
    now = int(datetime.now(timezone.utc).timestamp())

    def stamp(offset):
        return datetime.fromtimestamp(now + offset, timezone.utc).isoformat()

    rows = [dict(startTime=stamp(start), endTime=stamp(end),
                 event=dict(id=key, mode=mode, map=name))
            for key, mode, name, start, end in [
                (15000007, "gemGrab", "Hard Rock Mine", -3600, 3600),
                (15000024, "brawlBall", "Backyard Bowl", -3500, 7100),
                (15000367, "knockout", "Goldarm Gulch", -3400, 9300),
                (15000053, "heist", "Hot Potato", -3300, 9800),
                (15000005, "bounty", "Shooting Star", 3600, 7200)]]
    save_cache(cache_path(db), dict(rows=rows, updated=now, retry=now + 900))
    page.clock.install()
    page.reload()
    for width in (1440, 320, 375, 390):
        page.set_viewport_size(dict(width=width, height=900))
        for tab, count in (("live", 4), ("next", 1), ("rank", 0)):
            page.locator(f"[data-tab={tab}]").click()
            assert page.locator(".mc article:visible").count() == count
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, tab)
            if tab == "live":
                page.locator(".mc-picture img:visible").evaluate_all(
                    "imgs => Promise.all(imgs.map(img => img.decode()))")
                page.screenshot(path=out / f"{width}.png", full_page=False, animations='disabled')
    page.locator("[data-tab=live]").click()
    page.clock.fast_forward(3601000)
    assert page.get_by_text("Shooting Star").is_visible()
    assert not page.get_by_text("Hard Rock Mine").is_visible()
    assert page.get_by_text("Données anciennes", exact=False).is_visible()
    page.clock.fast_forward(10000000)
    assert page.get_by_text("Rotations expirées.").is_visible()
    cache_path(db).write_bytes(b"invalid")
    page.reload()
    assert page.get_by_text("Rotations indisponibles.").is_visible()
    from app.main import templates

    templates.env.globals["ux_v2"] = False
    page.set_viewport_size(dict(width=1440, height=900))
    page.reload()
    assert page.locator("a[href='/map-center']").is_visible()
    assert not errors, errors
    browser.close()
