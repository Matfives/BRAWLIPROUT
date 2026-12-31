"""Mise en forme des courbes de trophées du compte et des brawlers."""

from datetime import datetime

from app.presentation import PARIS, format_number
from app.trophy_history import BrawlerTrophyPoint, TrophyPoint


def present_trophy_chart(
    points: tuple[TrophyPoint, ...], *, target_trophies: int | None = None, daily: bool = False,
    breaks: frozenset[datetime] = frozenset(), day=None,
) -> dict | None:
    if day:
        # La référence antérieure reste datée dans le tableau, sans écraser l’axe horaire.
        points = tuple(p for p in points if p.recorded_at >= day.start)
    if daily:
        # Les relevés arrivent dans l’ordre chronologique. Le dernier peut être incomplet.
        by_day = {point.recorded_at.astimezone(PARIS).date(): point for point in points}
        points = tuple(by_day.values())
    values = [point.trophies for point in points if point.trophies is not None]
    if not values:
        return None
    width, height = 738, 244
    left, top, right, bottom = 65, 20, 673, 209
    if daily:
        offsets = [day.toordinal() for day in by_day]
    else:
        first_date = points[0].recorded_at
        offsets = [(point.recorded_at - first_date).total_seconds() for point in points]
    elapsed = offsets[-1] - offsets[0]
    low, high = min(values), max(values)
    if target_trophies is not None:
        margin = max(30, (high - low) // 10)
        low = max(0, min(low, target_trophies) - margin)
        high = max(high, target_trophies) + margin
        left = max(left, len(format_number(high)) * 7 + 12)
    elif low == high:
        low, high = max(0, low - 2), high + 2

    def y(value: int) -> float:
        return round(bottom - (value - low) / (high - low) * (bottom - top), 2)

    positions, plotted, gaps = [], [], []
    segments: list[list[str]] = [[]]
    for point, offset in zip(points, offsets):
        fraction = (offset - offsets[0]) / elapsed if elapsed else 0.5
        x = round(left + fraction * (right - left), 2)
        position = {"x": x, "point": point}
        positions.append(position)
        if point.trophies is None:
            gaps.append(position)
            segments.append([])
            continue
        plot_y = y(point.trophies)
        reset = point.reached_prestige if isinstance(point, BrawlerTrophyPoint) else None
        plotted.append({"x": x, "y": plot_y, "point": point, "reset": reset})
        if reset is not None or point.recorded_at in breaks:
            segments.append([])
        segments[-1].append(f"{x},{plot_y}")

    date_ticks = [positions[0]]
    for entry in positions[1:-1]:
        if entry["x"] - date_ticks[-1]["x"] >= 132 and positions[-1]["x"] - entry["x"] >= 132:
            date_ticks.append(entry)
    if elapsed:
        date_ticks.append(positions[-1])

    date_format = "%d/%m/%Y"
    if not daily and elapsed < 2 * 86400:
        date_format += " %H:%M:%S" if 0 < elapsed < 60 else " %H:%M"
    values = sorted({round(low + (high - low) * tick / 4) for tick in range(5)})
    return {
        "width": width, "height": height, "daily": daily,
        "left": left, "top": top, "right": right, "bottom": bottom,
        "points": plotted,
        "gaps": gaps,
        "target_y": y(target_trophies) if target_trophies is not None else None,
        "segments": [" ".join(segment) for segment in segments if len(segment) > 1],
        "y_ticks": [(y(value), value) for value in values],
        "x_ticks": [
            (entry["x"], entry["point"].recorded_at.astimezone(day.zone).strftime("%H:%M %Z") if day else
             entry["point"].recorded_at.astimezone(PARIS).strftime(date_format))
            for entry in date_ticks
        ],
        "has_reset": any(entry["reset"] is not None for entry in plotted),
    }
