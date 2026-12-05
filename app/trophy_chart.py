"""Mise en forme de la courbe locale des relevés d'un brawler."""

from app.presentation import PARIS
from app.trophy_history import BrawlerTrophyPoint


def present_trophy_chart(points: tuple[BrawlerTrophyPoint, ...]) -> dict | None:
    if not points:
        return None

    width, height = 738, 244
    left, top, right, bottom = 65, 20, 673, 209
    first_date = points[0].recorded_at
    elapsed = (points[-1].recorded_at - first_date).total_seconds()
    low = min(point.trophies for point in points)
    high = max(point.trophies for point in points)
    if low == high:
        low, high = max(0, low - 2), high + 2

    def y(value: int) -> float:
        return round(bottom - (value - low) / (high - low) * (bottom - top), 2)

    plotted = []
    segments: list[list[str]] = [[]]
    for point in points:
        seconds = (point.recorded_at - first_date).total_seconds()
        fraction = seconds / elapsed if elapsed else 0.5
        x = round(left + fraction * (right - left), 2)
        plot_y = y(point.trophies)
        plotted.append({"x": x, "y": plot_y, "point": point})
        if point.reached_prestige is not None:
            segments.append([])
        segments[-1].append(f"{x},{plot_y}")

    date_ticks = [plotted[0]]
    for entry in plotted[1:-1]:
        if entry["x"] - date_ticks[-1]["x"] >= 132 and plotted[-1]["x"] - entry["x"] >= 132:
            date_ticks.append(entry)
    if elapsed:
        date_ticks.append(plotted[-1])

    date_format = "%d/%m/%Y"
    if elapsed < 2 * 86400:
        date_format += " %H:%M:%S" if 0 < elapsed < 60 else " %H:%M"
    values = sorted({round(low + (high - low) * tick / 4) for tick in range(5)})
    return {
        "width": width, "height": height,
        "left": left, "top": top, "right": right, "bottom": bottom,
        "points": plotted,
        "segments": [" ".join(segment) for segment in segments if len(segment) > 1],
        "y_ticks": [(y(value), value) for value in values],
        "x_ticks": [
            (entry["x"], entry["point"].recorded_at.astimezone(PARIS).strftime(date_format))
            for entry in date_ticks
        ],
        "has_reset": any(point.reached_prestige is not None for point in points),
    }
