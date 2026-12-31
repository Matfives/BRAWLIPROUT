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
from app.api_pause import ApiPause
from app.battle_archive import ArchiveWrite, save_battles
from app.brawl_api import BrawlAPIError, BrawlClient
from app.config import ConfigurationError, Settings, load_automatic_config, map_center_auto_enabled, withdrawn
from app.clubs import ClubService
from app.collection_metrics import CollectionMetrics, Cycle
from app.map_center import cache_path, refresh_automatically
from app.prestige_goals import mark_reached_goals
from app.ranked_history import save_ranked_profile
from app.stream_engine import StreamingEngine
from app.skin_collection import save_profile_skins
from app.trophy_history import TrophyProgress, save_trophy_points

LOGGER = logging.getLogger("uvicorn.error")
Origin = Literal["automatique", "manuelle", "recherche", "streaming"]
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
    last_success_at: datetime | None = None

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


async def _fetch_section(coroutine, on_limit):
    try:
        return await coroutine, None
    except BrawlAPIError as error:
        if error.status_code == 429:
            on_limit(error.retry_after)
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
        self.streaming = StreamingEngine(self)
        self.resume_at = 0.0
        self.backoff = 0
        self.retry_base = 30
        self._stream_tags = {}
        self.timer = monotonic
        self._slots = asyncio.Semaphore(4)
        self._pace = asyncio.Lock()
        self._next_request = 0.0
        self.api_pause = ApiPause(cache_path(archive_path).with_suffix(".api.pause"), lambda: self.timer())
        self.clubs = ClubService(archive_path, client_factory, self.metrics, self.api_pause)

    def is_collecting(self, player_tag: str) -> bool:
        return player_tag in self._in_flight

    def latest(self, player_tag: str) -> CollectionResult | None:
        return None if withdrawn(player_tag) else self._latest.get(player_tag)

    async def profile_result(self, player_tag: str) -> CollectionResult | None:
        """Lit le profil disponible ou attend une collecte déjà lancée."""
        latest = self.latest(player_tag)
        if latest is not None and latest.profile is not None:
            return latest

        task = self._in_flight.get(player_tag)
        if task is not None:
            return await asyncio.shield(task)
        return latest

    @property
    def cooldown(self):
        return max(self.api_pause.remaining(), self.resume_at - self.timer())

    def can_stream(self):
        # Deux places restent disponibles pour le cycle normal et les consultations.
        return sum(tag in self.streaming.live for tag in self._in_flight) < 2 and len(self._in_flight) < 4

    def reserve(self, settings, origin, *, update_legacy, admin=False):
        tag = settings.player_tag
        if withdrawn(tag):
            return None
        task = self._in_flight.get(tag)
        if task is None:
            if self.cooldown:
                return None
            generation = self.streaming.generation(tag)
            last = self._stream_tags.get(tag)
            recent = self.latest(tag)
            if generation and recent and recent.cached_at is not None and (not last or last[1] != generation):
                # Départ juste après une collecte normale. Ne pas prendre de
                # référence antérieure au départ ni rappeler immédiatement l’API.
                remaining = (5 if admin else 60) - (self.timer() - recent.cached_at)
                if remaining > 0:
                    self.streaming.due[tag] = self.streaming.clock() + remaining
                    return None
            if last and (generation is None or generation == last[1]):
                age = self.timer() - last[0]
                if age < (5 if admin and origin == "manuelle" else 60):
                    return None
                self._stream_tags.pop(tag, None)
            if generation and origin in ("recherche", "manuelle") and not self.can_stream():
                return None
            task = asyncio.create_task(self._run(settings, origin, generation))
            self._in_flight[tag] = task
        if origin != "recherche" and update_legacy:
            self._personal_requests.add(tag)
        return task

    async def collect(self, settings: Settings, origin: Origin, *, update_legacy: bool = True) -> CollectionResult:
        task = self.reserve(settings, origin, update_legacy=update_legacy)
        if task is None:
            pause = self.cooldown
            if pause:
                return CollectionResult(profile_error="Trop de requêtes. API temporairement suspendue.",
                                        retry_after=pause)
            return self.latest(settings.player_tag) or CollectionResult(profile_error="Collecteur occupé.")
        return await asyncio.shield(task)

    async def collect_recent(self, settings: Settings) -> CollectionResult:
        """Partage une collecte en cours ou son résultat récent pour un tag recherché."""
        cached = self.latest(settings.player_tag)
        if (
            cached is not None and cached.cached_at is not None
            and self.timer() - cached.cached_at < SEARCH_CACHE_SECONDS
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
        self._stream_tags.clear()
        self.resume_at = self.backoff = 0
        self.streaming = StreamingEngine(self)

    async def _run(self, settings: Settings, origin: Origin, generation=None) -> CollectionResult:
        try:
            previous = self.latest(settings.player_tag)
            async with self._slots:
                if self.streaming.live:
                    async with self._pace:
                        await asyncio.sleep(max(0, self._next_request - monotonic()))
                        self._next_request = monotonic() + .2
                if self.cooldown:
                    return CollectionResult(profile_error="API suspendue.", retry_after=self.cooldown)
                if generation and self.streaming.generation(settings.player_tag) != generation:
                    return CollectionResult(profile_error="Session terminée.")
                async with self._client_factory() as client:
                    api = BrawlClient(client, settings, partial(self.metrics.record_api, origin))
                    limited = False

                    def on_limit(delay):
                        # Publier le 429 sans attendre la seconde réponse du même joueur.
                        nonlocal limited
                        if not limited:
                            self.backoff = min(8, self.backoff + 1)
                            limited = True
                        self.api_pause.defer(delay or min(900, self.retry_base * 2**(self.backoff-1)))

                    (profile, profile_error), (items, battles_error) = await asyncio.gather(
                        _fetch_section(api.profile(), on_limit), _fetch_section(api.battlelog(), on_limit)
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
            if not self.cooldown and profile is not None and items is not None:
                self.backoff = 0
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
            result.cached_at = self.timer()
            if result.complete:
                result.last_success_at = result.fetched_at
            elif previous:
                result.last_success_at = previous.fetched_at if previous.complete else previous.last_success_at
            self._latest[settings.player_tag] = result
            generation = generation or self.streaming.generation(settings.player_tag)
            if generation:
                self._stream_tags[settings.player_tag] = (self.timer(), generation)
                await self.streaming.receive(settings.player_tag, generation, result)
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
    collector.retry_base = min(30, interval_seconds)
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
    tags = {tag for tag in tags if not withdrawn(tag)}
    if cycle is not None:
        cycle.planned = len(tags) if not cycle.error else None

    pause = 0.0
    for tag in sorted(tags):
        if pause or collector.cooldown:
            await asyncio.sleep(max(pause, collector.cooldown))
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
            pause = result.retry_after or collector.cooldown
            LOGGER.info("Limite Supercell pour %s | attente d’au moins %g s", tag, pause)
    if (map_center_auto_enabled() and not pause and not collector.cooldown
            and not collector._in_flight and not collector.clubs.lock.locked()):
        async with collector._slots:
            if not collector.cooldown and not collector._in_flight:
                await _finish_archive_write(refresh_automatically, collector.archive_path, token, collector.api_pause)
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
