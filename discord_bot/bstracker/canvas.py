"""Primitives locales du format carré BSTracker. Aucun accès réseau."""

import json
import unicodedata
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .render import NA, PARIS, number

ASSETS = Path(__file__).with_name("assets")
GLYPHS = set(json.loads((ASSETS / "glyphs.json").read_text()))
PORTRAITS = json.loads((ASSETS / "portraits.json").read_text())
MODES = {"Brawl Ball": "brawlBall", "Razzia de gemmes": "gemGrab",
         "Survivant": "showdown", "Braquage": "heist"}
GOLD, WHITE, MUTED = "#ffca45", "#fafaf7", "#bdc0c8"
GREEN, RED = "#6be5ba", "#ff8c91"
BLACK, PANEL, BORDER = "#0e1014", "#1a1d23", "#30333b"


def clean(value):
    text = unicodedata.normalize("NFC", str(value))
    visible = "".join(c if ord(c) in GLYPHS else "?" for c in text
                      if unicodedata.category(c)[0] != "C")
    return " ".join(visible.split()) or NA


@lru_cache(maxsize=96)
def font(size, weight):
    face = ImageFont.truetype(ASSETS / "montserrat.ttf", size)
    face.set_variation_by_axes([weight])
    return face


def day(at):
    return at.astimezone(PARIS).strftime("%d/%m/%y") if at else NA


def delta_color(value):
    return GOLD if not value else GREEN if value > 0 else RED


def reduce_points(points, buckets=120):
    """Conserver extrémités, extrema locaux horodatés et ruptures de série."""
    if len(points) <= buckets * 2:
        return points
    start = points[0].at
    span = (points[-1].at - start).total_seconds()
    groups = {}
    keep = {0, len(points)-1}
    for i, point in enumerate(points):
        group = int((point.at-start).total_seconds() * buckets / span)
        lo, hi = groups.get(group, (i, i))
        groups[group] = (i if point.value < points[lo].value else lo,
                         i if point.value > points[hi].value else hi)
        if i and point.break_before:
            keep.update((i-1, i))
    for pair in groups.values():
        keep.update(pair)
    return [points[i] for i in sorted(keep)]


class Canvas:
    def __init__(self, title, name, subtitle, collected, demo=False, avatar=None):
        self.image = Image.new("RGB", (1080, 1080), BLACK)
        self.draw = ImageDraw.Draw(self.image)
        for x in range(660, 1350, 75):
            self.draw.polygon([(x, 0), (x+38, 0), (x-90, 248), (x-128, 248)], fill="#17191d")
        self.draw.rectangle((0, 0, 1080, 8), GOLD)
        self.icon("logo-192.webp", 46, 37, 75)
        self.text(130, 73, "BSTracker", 43, 320, WHITE, 850)
        self.box(640, 42, 390, 64, GOLD, 15)
        self.text(835, 74, title.upper(), 29, 356, BLACK, 850, "m")
        left = 51
        if avatar:
            # L'API peut uniquement désigner un fichier de l'inventaire local.
            if self.icon(f"brawler-portraits/{avatar}.webp", 52, 136, 108):
                left = 184
        self.text(left, 170, name, 61, 1020-left, WHITE, 850)
        self.text(left+2, 231, subtitle, 28, 1020-left, GOLD, 650)
        self.line(974)
        self.text(52, 1019, collected, 23, 515, MUTED, 600)
        if demo:
            self.box(573, 996, 196, 46, "#3c3017", 12)
            self.text(671, 1019, "DÉMO FICTIVE", 20, 178, GOLD, 800, "m")
        self.text(1028, 1019, "bstracker.fr", 32, 250, GOLD, 800, "r")

    def box(self, x, y, w, h, color=PANEL, radius=22):
        self.draw.rounded_rectangle((x, y, x+w, y+h), radius, color)

    def line(self, y):
        self.draw.line((52, y, 1028, y), fill=BORDER, width=2)

    def text(self, x, y, value, size, width, color=WHITE, weight=700, align="l"):
        value = clean(NA if value is None else value)
        face = font(size, weight)
        while size > 22 and face.getlength(value) > width:
            size -= 2
            face = font(size, weight)
        if face.getlength(value) > width:
            lo, hi = 0, len(value)
            while lo < hi:
                mid = (lo + hi + 1)//2
                if face.getlength(value[:mid]+"…") <= width:
                    lo = mid
                else:
                    hi = mid-1
            value = value[:lo]+"…"
        self.draw.text((x, y), value, font=face, fill=color, anchor=align+"m")

    def icon(self, relative, x, y, size):
        path = ASSETS / relative
        if not path.is_file():
            return False
        with Image.open(path) as source:
            sprite = ImageOps.contain(source.convert("RGBA"), (size, size), Image.Resampling.LANCZOS)
            self.image.paste(sprite, (x + (size-sprite.width)//2, y + (size-sprite.height)//2), sprite)
        return True

    def portrait(self, name, x, y, size):
        ident = PORTRAITS.get((name or "").casefold())
        if ident:
            return self.icon(f"brawler-portraits/{ident}.webp", x, y, size)
        if name in MODES:
            return self.icon(f"mode-icons/{MODES[name]}.webp", x, y, size)
        return False

    def metrics(self, y, items, h=140):
        step = 996 // len(items)
        for i, (label, value, *color) in enumerate(items):
            x = 52 + i * step
            self.box(x, y, step-20, h)
            self.text(x+22, y+h*.32, label.upper(), 23, step-64, MUTED, 700)
            self.text(x+22, y+h*.69, value, 44, step-64, color[0] if color else WHITE, 800)

    def row(self, y, label, value, icon=None, color=WHITE):
        x = 58
        if icon and self.portrait(icon, x, y-32, 64):
            x += 83
        self.text(x, y, label, 33, 542-x, WHITE, 700)
        self.text(1023, y, value, 32, 466, color, 750, "r")

    def chart(self, y, name, points, color=GOLD, height=202):
        self.box(52, y, 976, height)
        self.text(79, y+39, name, 28, 300, WHITE, 750)
        if not points:
            self.text(80, y+height*.66, "Aucun relevé disponible", 28, 740, MUTED)
            return
        first, last = points[0], points[-1]
        dates = day(first.at) + " – " + day(last.at)
        self.text(1000, y+39, dates, 23, 357, MUTED, 600, "r")
        self.text(80, y+height*.53, number(last.value), 43, 269, color, 800)
        broken = any(p.break_before for p in points[1:])
        caption = "Un seul relevé" if len(points) == 1 else "Séries séparées" if broken else (
            number(last.value-first.value, True) + " au total")
        self.text(80, y+height-37, caption, 23, 270, MUTED, 600)
        points = reduce_points(points)
        low, high = min(p.value for p in points), max(p.value for p in points)
        span = (last.at-first.at).total_seconds() or 1
        for frac in [0, .5, 1]:
            yy = y+74+(height-106)*frac
            self.draw.line((380, yy, 990, yy), fill="#36393f", width=2)
        prev = None
        for p in points:
            x = 380 + (p.at-first.at).total_seconds()*610/span
            ratio = (high-p.value)/(high-low) if high != low else .5
            yy = y + 74 + (height-106)*ratio
            if prev and not p.break_before:
                self.draw.line((*prev, x, yy), fill=color, width=5)
            if not prev or p.break_before or p == last:
                self.draw.ellipse((x-6, yy-6, x+6, yy+6), fill=color)
            prev = (x, yy)

    def png(self):
        buf = BytesIO()
        self.image.save(buf, format="PNG", compress_level=4)
        return buf.getvalue()
