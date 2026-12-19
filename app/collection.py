"""Une seule collecte du profil et du journal à la fois pour chaque joueur."""

import asyncio
import logging
import sqlite3
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from time import monotonic
from typing import Literal

import httpx

from app.account_prestige_trophies import save_account_prestige_trophies
from app.accounts import read_primary_tags
from app.battle_archive import ArchiveWrite, save_battles
from app.brawl_api import BrawlAPIError, BrawlClient
from app.config import ConfigurationError, Settings, load_automatic_config
from app.clubs import ClubService
from app.collection_metrics import CollectionMetrics, Cycle
from app.prestige_goals import mark_reached_goals
from app.ranked_history import save_ranked_profile
from app.skin_collection import save_profile_skins
from app.trophy_history import TrophyProgress, save_trophy_points

LOGGER = logging.getLogger("uvicorn.error")
Origin = Literal["automatique", "manuelle", "recherche"]
SEARCH_CACHE_SECONDS = 60


@dataclass
class CollectionResult:
    profile: dict | None = None
    items: list | None = None
    profile_error: str | None = None
    battles_error: str | None = None
    fetched_at: datetime | None = None
    trophy_progress: TrophyProgress | None = None
    trophy_error: bool = False
    archive_count: int | None = None
    archive_error: bool = False
    profile_not_found: bool = False
    cached_at: float | None = None
    retry_after: float | None = None  # None sans 429, zéro sans délai exploitable.
    inserted: int = 0
    duplicates: int = 0
    coverage_warning: bool = False

    @property
    def complete(self) -> bool:
        return (self.profile is not None and self.items is not None
                and self.trophy_progress is not None and self.archive_count is not None
                and not (self.profile_error or self.battles_error or self.archive_error or self.trophy_error))


def log_collection(origin: Origin, profile_status: str, journal_status: str, *, player_tag: str = "") -> None:
    LOGGER.info(
        "%s collecte %s | profil=%s | journal=%s%s",
        datetime.now(timezone.utc).isoformat(timespec="seconds"),
        origin,
        profile_status,
        journal_status,
        f" | joueur={player_tag}" if player_tag else "",
    )


async def _fetch_section(coroutine):
    try:
        return await coroutine, None
    except BrawlAPIError as error:
        return None, error
    except Exception:
        # Une erreur de transport inattendue ne doit ni exposer ses en-têtes,
        # ni empêcher l'autre route de terminer sa récupération.
        return None, BrawlAPIError("La récupération a échoué. Réessaie dans un instant.")


async def _finish_archive_write(write: Callable[..., None], *args) -> None:
    saving = asyncio.create_task(asyncio.to_thread(write, *args))
    try:
        await asyncio.shield(saving)
    except asyncio.CancelledError:
        # Les transactions SQLite déjà lancées se terminent avant l'arrêt.
        await saving
        raise


class Collector:
    def __init__(
        self,
        archive_path: Path,
        client_factory: Callable[[], AbstractAsyncContextManager[httpx.AsyncClient]] = httpx.AsyncClient,
    ):
        self.archive_path = archive_path
        self._client_factory = client_factory
        self._in_flight: dict[str, asyncio.Task[CollectionResult]] = {}
        self._latest: dict[str, CollectionResult] = {}
        self._personal_requests: set[str] = set()
        self.metrics = CollectionMetrics()
        self.clubs = ClubService(archive_path, client_factory, self.metrics)

    def is_collecting(self, player_tag: str) -> bool:
        return player_tag in self._in_flight

    def latest(self, player_tag: str) -> CollectionResult | None:
        return self._latest.get(player_tag)

    async def profile_result(self, player_tag: str) -> CollectionResult | None:
        """Lit le profil disponible ou attend une collecte déjà lancée."""
        latest = self.latest(player_tag)
        if latest is not None and latest.profile is not None:
            return latest

        task = self._in_flight.get(player_tag)
        if task is not None:
            return await asyncio.shield(task)
        return latest

    async def collect(self, settings: Settings, origin: Origin, *, update_legacy: bool = True) -> CollectionResult:
        # Sur la boucle du serveur, aucun await ne sépare la recherche du démarrage.
        if origin != "recherche" and update_legacy:
            self._personal_requests.add(settings.player_tag)
        task = self._in_flight.get(settings.player_tag)
        if task is None:
            task = asyncio.create_task(self._run(settings, origin))
            self._in_flight[settings.player_tag] = task
        # La fermeture d'un onglet ne doit pas annuler le travail partagé.
        return await asyncio.shield(task)

    async def collect_recent(self, settings: Settings) -> CollectionResult:
        """Partage une collecte en cours ou son résultat récent pour un tag recherché."""
        cached = self.latest(settings.player_tag)
        if (
            cached is not None and cached.cached_at is not None
            and monotonic() - cached.cached_at < SEARCH_CACHE_SECONDS
            and not self.is_collecting(settings.player_tag)
        ):
            return cached
        return await self.collect(settings, "recherche")

    async def aclose(self) -> None:
        tasks = list(self._in_flight.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._in_flight.clear()
        self._latest.clear()
        self._personal_requests.clear()

    async def _run(self, settings: Settings, origin: Origin) -> CollectionResult:
        try:
            previous = self.latest(settings.player_tag)
            async with self._client_factory() as client:
                api = BrawlClient(client, settings, partial(self.metrics.record_api, origin))
                (profile, profile_error), (items, battles_error) = await asyncio.gather(
                    _fetch_section(api.profile()), _fetch_section(api.battlelog())
                )
            result = CollectionResult(
                profile=profile, profile_error=str(profile_error) if profile_error else None,
                items=items, battles_error=str(battles_error) if battles_error else None,
                profile_not_found=profile_error is not None and profile_error.status_code == 404,
                retry_after=max(
                    (error.retry_after or 0.0 for error in (profile_error, battles_error)
                     if error is not None and error.status_code == 429),
                    default=None,
                ),
            )
            if profile is not None or items is not None:
                result.fetched_at = datetime.now(timezone.utc)
                await _finish_archive_write(self._save, settings.player_tag, result)
                result.coverage_warning = bool(
                    previous and previous.archive_count and result.items is not None
                    and result.inserted == len(result.items) >= 25
                )
                # La collecte personnelle peut avoir rejoint une recherche en cours.
                if profile is not None and settings.player_tag in self._personal_requests:
                    await _finish_archive_write(self._save_personal, settings.player_tag, profile)
            self._log_result(origin, settings.player_tag, result)
            result.cached_at = monotonic()
            self._latest[settings.player_tag] = result
            return result
        finally:
            self._in_flight.pop(settings.player_tag, None)
            self._personal_requests.discard(settings.player_tag)

    def _save(self, player_tag: str, result: CollectionResult) -> None:
        if result.profile is not None:
            try:
                save_ranked_profile(
                    self.archive_path, player_tag, result.profile, result.fetched_at or datetime.now(timezone.utc),
                )
            except (sqlite3.Error, UnicodeError):
                LOGGER.warning("L’archive du classement n’a pas pu être mise à jour.")
            try:
                save_account_prestige_trophies(
                    self.archive_path, player_tag, result.profile,
                    recorded_at=result.fetched_at or datetime.now(timezone.utc),
                )
            except sqlite3.Error:
                LOGGER.warning("L’archive des trophées de prestige n’a pas pu être mise à jour.")
            try:
                result.trophy_progress = save_trophy_points(self.archive_path, player_tag, result.profile)
            except (sqlite3.Error, OverflowError, UnicodeError):
                result.trophy_error = True
            try:
                mark_reached_goals(self.archive_path, player_tag, result.profile, account_goals=True)
            except sqlite3.Error:
                LOGGER.warning("Les objectifs des comptes n’ont pas pu être mis à jour.")
            try:
                save_profile_skins(self.archive_path, player_tag, result.profile)
            except sqlite3.Error:
                LOGGER.warning("Les observations de skins n’ont pas pu être archivées.")
        if result.items is not None:
            try:
                write = ArchiveWrite()
                result.archive_count = save_battles(self.archive_path, player_tag, result.items, write)
                result.inserted, result.duplicates = write.inserted, write.duplicates
            except sqlite3.Error:
                result.archive_error = True

    def _save_personal(self, player_tag: str, profile: dict) -> None:
        try:
            mark_reached_goals(self.archive_path, player_tag, profile)
        except sqlite3.Error:
            LOGGER.warning("L’archive des objectifs de prestige n’a pas pu être mise à jour.")

    @staticmethod
    def _log_result(origin: Origin, player_tag: str, result: CollectionResult) -> None:
        profile_status = "erreur API"
        if result.profile is not None:
            if result.trophy_error:
                profile_status = "reçu, suivi indisponible"
            elif result.trophy_progress is None:
                profile_status = "reçu, trophées absents"
            else:
                profile_status = "OK"
        journal_status = "erreur API"
        if result.items is not None:
            journal_status = "reçu, archive indisponible" if result.archive_error else f"OK ({len(result.items)} reçues)"
        log_collection(origin, profile_status, journal_status, player_tag=player_tag)


async def _collect_cycle(collector: Collector, interval_seconds: float) -> float:
    cycle = collector.metrics.active
    token, legacy_tag = await asyncio.to_thread(load_automatic_config)
    try:
        tags = await asyncio.to_thread(read_primary_tags, collector.archive_path)
    except sqlite3.Error:
        LOGGER.warning("Les profils principaux n’ont pas pu être lus dans SQLite.")
        if cycle is not None:
            cycle.error = "Lecture des profils principaux indisponible."
        tags = set()
    if legacy_tag is not None:
        tags.add(legacy_tag)
    if cycle is not None:
        cycle.planned = len(tags) if not cycle.error else None

    pause = 0.0
    for tag in sorted(tags):
        if pause:
            await asyncio.sleep(pause)
            pause = 0.0
        try:
            result = await collector.collect(Settings(token, tag), "automatique", update_legacy=(tag == legacy_tag))
        except Exception:
            if cycle is not None:
                cycle.processed += 1
                cycle.failed += 1
                cycle.error = "Collecte d’un profil interrompue."
            log_collection("automatique", "collecte interrompue", "collecte interrompue", player_tag=tag)
            continue
        if cycle is not None:
            cycle.processed += 1
            cycle.successful += int(result.complete)
            cycle.failed += int(not result.complete)
            cycle.inserted += result.inserted
            cycle.duplicates += result.duplicates
            cycle.coverage_warnings += int(result.coverage_warning)
            if not result.complete and cycle.error is None:
                cycle.error = "Limitation Supercell (HTTP 429)." if result.retry_after is not None else "Collecte incomplète."
        if result.retry_after is not None:
            pause = result.retry_after or interval_seconds
            LOGGER.info("Limite Supercell pour %s | attente d’au moins %g s", tag, pause)
    return max(interval_seconds, pause)


async def collect_periodically(collector: Collector, interval_seconds: float) -> None:
    metrics = collector.metrics
    metrics.interval = interval_seconds
    metrics.running = True
    try:
        while True:
            metrics.next_at = None
            cycle = metrics.active = Cycle(datetime.now(timezone.utc))
            started = monotonic()
            delay = interval_seconds
            try:
                delay = await _collect_cycle(collector, interval_seconds)
            except ConfigurationError:
                cycle.error = "Configuration Supercell indisponible."
                log_collection("automatique", "ignoré (configuration)", "ignoré (configuration)")
            except Exception:
                cycle.error = "Cycle interrompu."
                log_collection("automatique", "collecte interrompue", "collecte interrompue")
            cycle.ended_at = datetime.now(timezone.utc)
            cycle.seconds = monotonic() - started
            metrics.cycle_count += 1
            metrics.total_seconds += cycle.seconds
            if cycle.error:
                metrics.last_error = cycle.error
            metrics.last, metrics.active = cycle, None
            try:
                metrics.next_at = cycle.ended_at + timedelta(seconds=delay)
            except OverflowError:
                metrics.next_at = None
            await asyncio.sleep(delay)
    finally:
        metrics.running = False
        metrics.active = None
        metrics.next_at = None
