"""Captures et contrôles clavier sur la recette fictive dans Chromium ou Edge."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

from demo import configure, seed

out = Path(os.getenv("MAP_CENTER_CAPTURE_DIR", Path(__file__).parent / "captures"))
out.mkdir(parents=True, exist_ok=True)
with TemporaryDirectory() as folder, sync_playwright() as pw:
    db = configure(folder)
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
    seed(db)

    def capture(name, width, expected_images):
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, width)
        page.locator(".mc-picture img:visible").evaluate_all(
            "imgs => imgs.forEach(img => { img.loading = 'eager'; })"
        )
        page.wait_for_function(
            """count => {
              const images = [...document.querySelectorAll(".mc-picture img")]
                  .filter(img => img.getClientRects().length);
              return images.length === count && images.every(img => img.complete && img.naturalWidth > 0);
            }""", arg=expected_images, timeout=10000,
        )
        page.screenshot(path=out / f"{name}-{width}.png", full_page=width >= 900, animations="disabled")

    for width in (320, 375, 390, 1440):
        page.set_viewport_size(dict(width=width, height=900))
        page.reload()
        live = page.locator("[data-tab=live]")
        live.focus()
        page.keyboard.press("Enter")
        assert page.locator(".mc article:visible").count() == 4
        assert page.locator("#mc-mode option[value=bounty]").get_attribute("hidden") is not None
        capture("rotations", width, 4)
        page.locator("#mc-sort").select_option("name")
        assert page.locator(".mc article:visible h2").first.inner_text() == "Backyard Bowl"
        page.locator("#mc-mode").select_option("gemGrab")
        assert page.locator(".mc article:visible").count() == 1
        page.locator("#mc-sort").select_option("time")
        page.locator("[data-tab=next]").press("Space")
        assert page.get_by_role("link", name="Shooting Star", exact=False).is_visible()
        assert page.locator(".mc-filters").is_hidden()
        capture("a-venir", width, 1)
        page.locator("[data-tab=rank]").press("Enter")
        assert page.get_by_text("La liste officielle de la saison", exact=False).is_visible()
        live.press("Enter")
        page.locator("#mc-mode").select_option("gemGrab")
        link = page.get_by_role("link", name="Hard Rock Mine", exact=False)
        link.focus()
        link.press("Enter")
        assert page.get_by_role("heading", name="Hard Rock Mine").is_visible()
        assert page.get_by_text("Expiré", exact=True).is_visible()
        capture("fiche", width, 1)
        page.get_by_text("Agrandir le plan").press("Enter")
        assert page.get_by_role("dialog").is_visible()
        page.keyboard.press("Escape")
        assert not page.get_by_role("dialog").is_visible()
        page.get_by_role("link", name="Map Center", exact=False).filter(has_text="←").press("Enter")

        page.wait_for_load_state()
        assert page.locator("#mc-mode").input_value() == "gemGrab"
        page.goto("http://testserver/map-center")

    page.clock.install()
    page.reload()
    page.clock.fast_forward(3601000)
    assert page.get_by_text("Shooting Star").is_visible()
    assert page.get_by_text("Données anciennes", exact=False).is_visible()
    page.locator("[data-tab=next]").press("Enter")
    assert page.get_by_text("Aucune rotation à venir annoncée.").is_visible()
    capture("sans-annonce", 1440, 0)
    assert not errors, errors
    browser.close()
