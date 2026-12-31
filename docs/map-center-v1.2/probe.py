"""Sonde ponctuelle du contrat. À lancer dans un terminal interactif isolé."""

import json
import sys
import warnings
from collections import Counter
from datetime import datetime, timezone
from getpass import GetPassWarning, getpass

import httpx

from app.battle_time import parse_battle_time
from app.map_center import MAX_BYTES, ROTATION_URL, normalize


def inspect(payload, now):
    if not isinstance(payload, list):
        print(f"JSON racine {type(payload).__name__}. Examiner le Swagger authentifié.")
        return
    row_fields = Counter()
    event_fields = Counter()
    states = Counter()
    starts, ends = [], []
    for row in payload:
        if not isinstance(row, dict):
            continue
        row_fields.update(key for key in ("startTime", "endTime", "slotId", "event") if key in row)
        event = row.get("event")
        if isinstance(event, dict):
            event_fields.update(key for key in ("id", "mode", "map", "modeId") if key in event)
        start, end = parse_battle_time(row.get("startTime")), parse_battle_time(row.get("endTime"))
        if start and end and start < end:
            starts.append(start)
            ends.append(end)
            states["expiré" if end <= now else "futur" if start > now else "actuel"] += 1
    print("Observation UTC", now.isoformat(), "| entrées", len(payload))
    print("Présence des champs attendus", dict(row_fields), dict(event_fields))
    print("États observés", dict(states))
    if starts:
        print("Dernier début", max(starts).isoformat(), "| dernière fin", max(ends).isoformat())
    try:
        normalize(payload)
    except ValueError:
        print("Réponse incompatible avec le modèle V1.2.")
    else:
        print("Réponse compatible avec le modèle V1.2 pour cet échantillon.")


def main():
    if not sys.stdin.isatty():
        raise SystemExit("Un terminal interactif est requis.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        try:
            token = getpass("Clé Supercell de test dédiée (saisie masquée) : ").strip()
        except GetPassWarning:
            raise SystemExit("Saisie masquée indisponible sur ce terminal.") from None
    if not token or not token.isascii() or any(char.isspace() for char in token):
        raise SystemExit("Format de clé invalide.")
    try:
        with httpx.Client(trust_env=False, timeout=httpx.Timeout(10, connect=5)) as client:
            with client.stream("GET", ROTATION_URL, follow_redirects=False,
                               headers={"Authorization": f"Bearer {token}", "Accept-Encoding": "identity"}) as response:
                print("HTTP", response.status_code)
                if response.status_code != 200:
                    return 1
                if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                    print("Encodage de réponse inattendu.")
                    return 1
                data = bytearray()
                for chunk in response.iter_bytes():
                    if len(chunk) > MAX_BYTES - len(data):
                        print("Réponse supérieure à 256 Kio.")
                        return 1
                    data.extend(chunk)
        inspect(json.loads(data), datetime.now(timezone.utc))
    except (httpx.HTTPError, ValueError, RecursionError):
        print("Requête ou lecture JSON impossible.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
