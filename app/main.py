"""Recherche publique, tableau de bord du compte et historique de jeu."""

import asyncio
import os
import sqlite3
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlencode

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.battle_types import SHOWDOWN_FORMATS, TROPHY_MODES
from app.brand import site_brand
from app.discord_api import router as discord_router
from app.domain_migration import public_redirect
from app.seo import PUBLIC_PAGES, public_page, seo_router, structured_data
from app.play_session_pages import play_session_router
from app.account_pages import ACCOUNT_UNAVAILABLE, NO_STORE, account_router, current_session, read_account_form, require_csrf
from app.account_prestige_trophies import (
    AccountPrestigeTrophyHistory, prestige_trophy_total, read_account_prestige_trophy_history,
)
from app.club_pages import club_router
from app.club_rankings import run as run_club_rankings
from app.weekly_pages import weekly_router
from app.dashboard import Dashboard, read_day
from app.daily import DAILY, request_day
from app.game_images import cached_club_tag, cached_icon, game_image, member_icon, player_icon, profile_club, rank_info
from app.esport_pages import esport_router
from app.admin_pages import admin_page_context, admin_router
from app.stream_engine import recover
from app.streaming import broadcast_router, studio_router, HEADERS as STUDIO_HEADERS
from app.settings_pages import settings_router
from app.analytics import analytics_context, analytics_enabled
from app.legal import legal_context, legal_router
from app.retention_state import observe_following
from app.accounts import AccountScopeExpired, read_favorites, replacement_preview, save_primary_profile, set_favorite
from app.battle_stats import BattleResults, battle_outcome
from app.battle_archive import (
    BRAWLER_HISTORY_LIMIT,
    RANKED_HISTORY_LIMIT,
    read_archive,
    read_brawler_battle_summary,
)
from app.brawler_catalog import brawler_catalog, brawler_display_name, brawler_portrait_path
from app.collection import CollectionResult, Collector, collect_periodically
from app.config import (
    ROOT_DIR, ConfigurationError, Settings, community_meta_enabled, ranked_v3_enabled, load_collect_interval, load_database_path,
    normalize_tag, withdrawn,
)
from app.equipment_catalog import read_equipment_totals
from app import community_meta, map_center
from app.map_previews import find_map_preview, read_map_preview
from app.player_collection import PlayerCollection, brawler_equipment, brawler_rarity, summarize_player_collection
from app.player_pages import (
    account_player, canonical_player_path, player_page_context, player_path, player_url, require_account_scope,
    require_current_player_form, require_local_scope, require_primary_scope, require_public_stats_scope,
)
from app.prestige_goals import (
    SQLITE_MAX_INTEGER,
    PrestigeGoal,
    PrestigeGoalHistory,
    PrestigeGoalProgress,
    calculate_goal_history,
    calculate_goal_progress,
    read_prestige_goals,
    remove_prestige_goal,
    save_prestige_goal,
)
from app.presentation import (
    BRAWLER_SORT_OPTIONS,
    PARIS,
    format_number,
    format_percent,
    present_battles,
    present_brawlers,
    present_profile,
    present_trophy_progress,
    prestige_level_total,
)
from app.proxy_network import validate_configured_proxy_network
from app.ranked_v3.report import ranked_dashboard
from app.ranked_stats import COMPARISON_SORTS, RANKED_PERIODS, RankedFilters, read_ranked_report
from app.skin_catalog import (
    SKIN_IMAGES_PATH,
    SKIN_RARITIES,
    read_skin_image,
    search_skins,
    skin_brawler_options,
    skin_catalog,
    skin_catalog_by_id,
)
from app.skin_collection import read_skin_collection, set_manual_skin
from app.trophy_chart import present_trophy_chart
from app.trophy_map_stats import (
    MODE_ICONS, SURVIVOR_FORMATS, TROPHY_MAP_PERIODS, TrophyMapFilters, read_mode_index, read_trophy_map_report,
)
from app.trophy_history import (
    AccountTrophyHistory,
    BrawlerHistory,
    BrawlerTrophyObservation,
    BrawlerTrophyObservations,
    read_account_trophy_history,
    read_brawler_history,
    read_brawler_progress,
    read_brawler_trophy_observations,
    read_brawler_trophy_timelines,
)
from app.weekly_brawler_gains import WeeklyBrawlerGains, read_weekly_brawler_gains

TROPHY_PERIODS = {
    **DAILY,
    "7": ("7 jours", 7),
    "30": ("30 jours", 30),
    "all": ("Tout le suivi", None),
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_configured_proxy_network()
    withdrawn(None)  # Valider la liste avant de démarrer la collecte.
    collector = app.state.collector
    collector.archive_path.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(recover, collector.archive_path)
    await asyncio.to_thread(observe_following, collector.archive_path)
    streaming = asyncio.create_task(collector.streaming.run(), name="streaming-schedule")
    rankings = asyncio.create_task(run_club_rankings(collector.clubs), name="club-rankings")
    clubs = asyncio.create_task(collector.clubs.run(), name="club-schedule")
    schedule = asyncio.create_task(
        collect_periodically(collector, load_collect_interval()), name="brawl-collect-schedule"
    )
    try:
        yield
    finally:
        schedule.cancel()
        rankings.cancel()
        clubs.cancel()
        streaming.cancel()
        await asyncio.gather(schedule, clubs, rankings, streaming, return_exceptions=True)
        await collector.aclose()


app = FastAPI(title=site_brand.name, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.state.collector = Collector(load_database_path())
app.mount("/static", StaticFiles(directory=ROOT_DIR / "app" / "static"), name="static")


@app.middleware("http")
async def protect_account_responses(request: Request, call_next):
    if request.scope["path"] == "/static/analytics.js" and not analytics_enabled():
        return Response(status_code=404, headers={"Cache-Control": "no-store"})
    if request.method in ("GET", "HEAD"):
        path = request.scope["path"].rstrip("/")
        candidate = None
        if path.startswith("/joueurs/"):
            candidate = path.split("/")[2]
        elif path == "/joueurs" or (path == "/recaps" and request.query_params.get("type_bilan") != "club"):
            candidate = request.query_params.get("tag")
        for candidate in (candidate, request.query_params.get("teammate") if path.endswith("/ranked") else None):
            if not candidate:
                continue
            try:
                normalized = normalize_tag(candidate)
            except ConfigurationError:
                normalized = None  # Les contrôleurs gardent leur traitement des tags invalides.
            if withdrawn(normalized):
                return Response(status_code=404, headers={**NO_STORE, "X-Robots-Tag": "noindex, nofollow"})
    redirect = public_redirect(request, templates.env.globals["site_brand"])
    if redirect is not None:
        return redirect
    response = await call_next(request)
    path = request.scope["path"]
    if path.startswith("/static/") and not request.scope["query_string"]:
        if response.status_code == 200 and path.startswith("/static/brand/"):
            response.headers["Cache-Control"] = "public, max-age=86400"
    elif response.status_code == 200 and path in ("/robots.txt", "/sitemap.xml"):
        response.headers["X-Robots-Tag"] = "noindex"
    elif response.status_code != 200 or not public_page(request):
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    if getattr(request.state, "account_session", None) is not None:
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, _error: RequestValidationError) -> Response:
    return JSONResponse(
        {"detail": "Requête invalide."}, status_code=422,
        headers={**NO_STORE, "Referrer-Policy": "no-referrer"},
    )


templates = Jinja2Templates(directory=ROOT_DIR / "app" / "templates", context_processors=[player_page_context, admin_page_context, analytics_context, legal_context])
templates.env.globals.update(
    community_meta_enabled=community_meta_enabled,
    daily_options=DAILY,
    site_brand=site_brand, public_page=public_page, public_pages=PUBLIC_PAGES, structured_data=structured_data,
    ux_v2=os.getenv("BRAWL_UX_V2", "1") != "0",
    cached_club_tag=cached_club_tag, cached_icon=cached_icon, game_image=game_image, rank_info=rank_info,
    brawler_display_name=brawler_display_name, brawler_portrait_path=brawler_portrait_path, player_url=player_url,
)
templates.env.filters["format_number"] = format_number
templates.env.filters["format_percent"] = format_percent
templates.env.filters["paris_date"] = lambda date: date.astimezone(PARIS).strftime("%d/%m/%Y")
templates.env.filters["paris_datetime"] = lambda date: date.astimezone(PARIS).strftime("%d/%m/%Y à %H:%M:%S")


local_pages = APIRouter(prefix="/local", dependencies=[Depends(require_local_scope)])
player_pages = APIRouter(dependencies=[Depends(require_primary_scope)])
public_stats = APIRouter(prefix="/joueurs/{tag}", dependencies=[Depends(require_public_stats_scope)])


@app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
def home(request: Request):
    session = current_session(request)
    favorites, favorites_error = [], False
    if session is not None:
        try:
            favorites = read_favorites(request.app.state.collector.archive_path, session.account.id)
        except sqlite3.Error:
            favorites_error = True
    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={
            "favorites": favorites, "favorites_error": favorites_error,
            "account_deleted": session is None and request.query_params.get("compte") == "supprime",
        },
        headers=NO_STORE,
    )


async def _profile_context(
    collector: Collector, player_tag: str | None, result: CollectionResult | None, *, public: bool = False,
) -> dict:
    snapshot = result or CollectionResult()
    raw = snapshot.profile or {}
    context = {
        "avatar_url": player_icon(raw) or member_icon(collector, player_tag),
        "player_club": await asyncio.to_thread(profile_club, collector, raw, player_tag),
        "profile": present_profile(snapshot.profile) if snapshot.profile is not None else None,
        "battles": [],
        "player_tag": player_tag,
        "profile_error": snapshot.profile_error,
        "battles_error": snapshot.battles_error,
        "archive_count": snapshot.archive_count,
        "archive_error": snapshot.archive_error,
        "trophy_progress": None,
        "prestige_level": prestige_level_total(snapshot.profile),
        "fetched_at": None,
        "weekly_gains": WeeklyBrawlerGains(),
        "weekly_gains_error": False,
    }
    if snapshot.fetched_at is not None:
        context["fetched_at"] = snapshot.fetched_at.astimezone(PARIS).strftime("%d/%m/%Y à %H:%M:%S")
    if snapshot.trophy_error:
        context["trophy_progress"] = "Suivi des trophées indisponible."
    elif snapshot.trophy_progress is not None:
        progress = snapshot.trophy_progress
        context["trophy_progress"] = present_trophy_progress(
            progress.delta, progress.started_at, progress.only_baseline, public=public,
        )
    premium = templates.env.globals["ux_v2"]
    if premium:
        context["overview" if public else "board"] = Dashboard(compact=public)
        context["prestige_trophies"] = prestige_trophy_total(raw)
        if public:
            context.update(player_collection=summarize_player_collection(raw), equipment_totals=read_equipment_totals())
    if player_tag is None:
        return context

    items = snapshot.items
    if items is None:
        try:
            context["archive_count"], items = await asyncio.to_thread(
                read_archive, collector.archive_path, player_tag,
            )
        except (sqlite3.Error, OSError, ValueError):
            context["archive_error"] = True
    if items is not None:
        context["battles"] = present_battles(items, player_tag)

    try:
        options = {"results_reader": context["overview" if public else "board"].read} if premium else {}
        context["weekly_gains"] = await asyncio.to_thread(
            read_weekly_brawler_gains, collector.archive_path, player_tag, **options,
        )
    except (sqlite3.Error, OSError, ValueError):
        context["weekly_gains_error"] = True
        if premium:
            context["overview" if public else "board"] = Dashboard(compact=public)
    return context


@local_pages.get("/tableau-de-bord", response_class=HTMLResponse, name="local_dashboard")
@app.get("/tableau-de-bord", response_class=HTMLResponse, dependencies=[Depends(require_account_scope)])
async def dashboard(request: Request, refresh: bool = False, player_tag: str | None = None, period: str = "7"):
    collector = request.app.state.collector
    scope = request.state.player_scope
    if scope.account_id is not None:
        if scope.tag is None:
            return templates.TemplateResponse(
                request=request, name="dashboard.html", context={"needs_player": True},
                headers={"Cache-Control": "no-store"},
            )
        if refresh and player_tag is not None and player_tag != scope.tag:
            raise HTTPException(409, "Ton profil principal a changé. Recharge le tableau de bord.", headers=NO_STORE)
    player_tag = scope.tag
    day = request_day(request, period)
    if day:
        context = dict(rush_day=day, config_error=scope.config_error)
        if player_tag:
            try:
                context.update(await asyncio.to_thread(read_day, collector.archive_path, player_tag, day, overview=True))
                context["chart"] = present_trophy_chart(context["history"].points, day=day)
            except (sqlite3.Error, ValueError):
                context["archive_error"] = True
        return templates.TemplateResponse(request=request, name="daily_dashboard.html", context=context, headers=NO_STORE)
    result = collector.latest(player_tag) if player_tag is not None else None
    prior_success = result.fetched_at if result and result.complete else result.last_success_at if result else None
    config_error = None
    collection_in_progress = False
    try:
        settings = Settings.load(player_tag=player_tag)
    except ConfigurationError as error:
        config_error = str(error)
    else:
        collecting = collector.is_collecting(settings.player_tag)
        if refresh or (result is None and not collecting):
            result = await collector.collect(settings, "manuelle", update_legacy=scope.account_id is None)
        else:
            collection_in_progress = collecting

    context = await _profile_context(collector, player_tag, result)
    if scope.account_id is not None:
        try:
            goals = await asyncio.to_thread(
                read_prestige_goals, collector.archive_path, player_tag, account_id=scope.account_id,
            )
            context["active_goal"] = next((goal for goal in goals if not goal.reached), None)
        except sqlite3.Error:
            context["active_goal"] = None
    raw_profile = result.profile if result is not None else None
    # fetched_at peut aussi dater une réponse partielle (profil ou journal seul).
    complete = result is not None and result.complete
    success = result.fetched_at if complete else result.last_success_at if result else None
    success = success or prior_success
    interval = load_collect_interval()
    context.update(
        config_error=config_error,
        collection_in_progress=collection_in_progress,
        collection_error=result is not None and not complete,
        last_success_at=success,
        collecting_interval=round(interval / 60, 1),
        stale=success is not None and (datetime.now(timezone.utc) - success).total_seconds() > 2 * interval,
        player_collection=summarize_player_collection(raw_profile) if raw_profile is not None else PlayerCollection(),
        equipment_totals=read_equipment_totals(),
    )
    if scope.account_id is not None and raw_profile is None:
        account = current_session(request).account
        try:
            history = await asyncio.to_thread(read_account_trophy_history, collector.archive_path, player_tag, days=7)
            latest = history.latest
        except sqlite3.Error:
            latest = None
        context["profile"] = {
            "name": account.primary_name or player_tag,
            "tag": player_tag,
            "trophies": format_number(latest.trophies) if latest is not None else "—",
        }
        context["archived_profile"] = True
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context=context,
        headers={"Cache-Control": "no-store"},
    )


def _player_lookup_error(
    request: Request, tag: str, title: str, message: str, status_code: int, *, archive_tag: str | None = None,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="player_lookup.html",
        context={
            "search_value": tag, "lookup_error_title": title, "lookup_error_message": message,
            "archive_tag": archive_tag,
        },
        status_code=status_code,
        headers={"Cache-Control": "no-store"},
    )


def _searched_tag(request: Request, raw_tag: str) -> str | HTMLResponse:
    try:
        tag = normalize_tag(raw_tag)
        if withdrawn(tag):
            raise HTTPException(404, "Profil indisponible.", headers=NO_STORE)
        return tag
    except ConfigurationError:
        return _player_lookup_error(
            request, "", "Tag du joueur invalide", "Saisis un tag avec ou sans #, sans espace à l’intérieur.", 400,
        )


@app.get("/joueurs", response_class=HTMLResponse)
def search_player(request: Request, tag: str = ""):
    player_tag = _searched_tag(request, tag)
    if isinstance(player_tag, Response):
        return player_tag
    return RedirectResponse(
        request.url_for("searched_player_profile", tag=player_tag[1:]).path,
        status_code=303,
        headers={"Cache-Control": "no-store"},
    )


async def _lookup_player(request: Request, raw_tag: str) -> tuple[str, CollectionResult] | Response:
    player_tag = _searched_tag(request, raw_tag)
    if isinstance(player_tag, Response):
        return player_tag
    if raw_tag != player_tag[1:]:
        return RedirectResponse(
            canonical_player_path(request, player_tag), status_code=303, headers=NO_STORE,
        )
    try:
        settings = Settings.load(player_tag=player_tag)
    except ConfigurationError as error:
        return _player_lookup_error(
            request, player_tag, "Accès à l’API indisponible", str(error), 503, archive_tag=player_tag,
        )

    result = await request.app.state.collector.collect_recent(settings)
    if result.profile_not_found:
        return _player_lookup_error(
            request, player_tag, "Joueur introuvable", "Vérifie le tag affiché sur son profil Brawl Stars.", 404,
            archive_tag=player_tag,
        )
    if result.profile is None:
        return _player_lookup_error(
            request, player_tag, "Profil indisponible", result.profile_error or "Réessaie dans un instant.", 503,
            archive_tag=player_tag,
        )
    return player_tag, result


@app.get("/joueurs/{tag}", response_class=HTMLResponse)
async def searched_player_profile(request: Request, tag: str):
    lookup = await _lookup_player(request, tag)
    if isinstance(lookup, Response):
        return lookup
    player_tag, result = lookup
    collector = request.app.state.collector
    context = await _profile_context(collector, player_tag, result, public=True)
    session = await asyncio.to_thread(current_session, request)
    if session is not None:
        try:
            favorites = await asyncio.to_thread(read_favorites, collector.archive_path, session.account.id, tag=player_tag)
            context["is_favorite"] = bool(favorites)
            if session.account.primary_tag != player_tag:
                context["impact"] = await asyncio.to_thread(
                    replacement_preview, collector.archive_path, session.token, session.account, player_tag,
                )
        except sqlite3.Error:
            context["favorites_error"] = True
    return templates.TemplateResponse(
        request=request,
        name="player_lookup.html",
        context={**context, "searched_tag": player_tag},
        headers={"Cache-Control": "no-store"},
    )


async def _public_profile_snapshot(request: Request, player_tag: str) -> CollectionResult | Response:
    if withdrawn(player_tag):
        raise HTTPException(404, "Profil indisponible.", headers=NO_STORE)
    result = request.app.state.collector.latest(player_tag)
    if result is not None and result.profile is not None:
        return result
    lookup = await _lookup_player(request, player_tag[1:])
    return lookup if isinstance(lookup, Response) else lookup[1]


@app.post("/joueurs/{tag}/profil-principal")
async def set_primary_profile(request: Request, tag: str):
    player_tag = _searched_tag(request, tag)
    if isinstance(player_tag, Response):
        return player_tag
    login_path = request.url_for("account_login").path + "?joueur=" + player_tag[1:]
    headers = {"Cache-Control": "no-store"}
    session = await asyncio.to_thread(current_session, request)
    if session is None:
        return RedirectResponse(login_path, status_code=303, headers=headers)
    fields = await read_account_form(request)
    require_csrf(fields, session.csrf_token)
    profile_path = request.url_for("searched_player_profile", tag=player_tag[1:]).path
    current_tag = session.account.primary_tag
    if current_tag == player_tag:
        return RedirectResponse(profile_path, status_code=303, headers=headers)
    if fields.get("confirm_replace") != session.account.visible().primary_tag:
        return _player_lookup_error(
            request, player_tag, "Remplacement non confirmé",
            "Ton profil principal reste inchangé. Relance la recherche et vérifie le joueur à remplacer.", 409,
        )

    result = await _public_profile_snapshot(request, player_tag)
    if isinstance(result, Response):
        return result
    name = present_profile(result.profile)["name"]
    try:
        saved = await asyncio.to_thread(
            save_primary_profile, request.app.state.collector.archive_path, session.token, player_tag, name,
            expected_tag=current_tag, stream_confirm=fields.get("stream_confirm", ""),
        )
    except sqlite3.Error:
        raise HTTPException(503, ACCOUNT_UNAVAILABLE, headers=headers) from None
    if not saved:
        return _player_lookup_error(
            request, player_tag, "Choix non enregistré",
            "Ta session, ton profil principal ou le Streaming a changé. Relance la recherche pour confirmer ton choix.", 409,
        )
    return RedirectResponse(profile_path, status_code=303, headers=headers)


@app.post("/joueurs/{tag}/favori")
async def update_favorite(request: Request, tag: str):
    player_tag = _searched_tag(request, tag)
    if isinstance(player_tag, Response):
        return player_tag
    login_path = request.url_for("account_login").path + "?joueur=" + player_tag[1:]
    session = await asyncio.to_thread(current_session, request)
    if session is None:
        return RedirectResponse(login_path, status_code=303, headers=NO_STORE)

    fields = await read_account_form(request)
    require_csrf(fields, session.csrf_token)
    action = fields.get("action")
    if action not in ("add", "remove"):
        raise HTTPException(422, "Action de favori inconnue.", headers=NO_STORE)
    name = None
    if action == "add":
        result = await _public_profile_snapshot(request, player_tag)
        if isinstance(result, Response):
            return result
        name = present_profile(result.profile)["name"]

    try:
        saved = await asyncio.to_thread(
            set_favorite, request.app.state.collector.archive_path, session.token, player_tag, name=name,
        )
    except sqlite3.Error:
        raise HTTPException(503, "Tes favoris sont momentanément indisponibles.", headers=NO_STORE) from None
    profile_path = request.url_for("searched_player_profile", tag=player_tag[1:]).path
    if action == "remove" and fields.get("retour") == "favoris":
        profile_path = "/#favoris"
    return RedirectResponse(profile_path if saved else login_path, status_code=303, headers=NO_STORE)


@local_pages.get("/trophees", response_class=HTMLResponse, name="local_account_trophy_history")
@player_pages.get("/trophees", response_class=HTMLResponse)
@public_stats.get("/trophees", response_class=HTMLResponse, name="public_account_trophy_history")
async def account_trophy_history(request: Request, period: str = "7", series: str = "account"):
    period = period if period in TROPHY_PERIODS else "7"
    prestige_view = series == "prestige"
    day = request_day(request, period)
    context = {
        "rush_day": day,
        "period": period,
        "periods": TROPHY_PERIODS,
        "prestige_view": prestige_view,
        "history": AccountPrestigeTrophyHistory() if prestige_view else AccountTrophyHistory(),
        "config_error": None,
        "archive_error": False,
    }
    scope = request.state.player_scope
    player_tag = scope.tag
    if player_tag is None:
        context["config_error"] = scope.config_error
    else:
        read_history = read_account_prestige_trophy_history if prestige_view else read_account_trophy_history
        try:
            path = request.app.state.collector.archive_path
            if day:
                history = await asyncio.to_thread(read_day, path, player_tag, day, prestige=prestige_view)
            else:
                history = await asyncio.to_thread(read_history, path, player_tag, days=TROPHY_PERIODS[period][1])
        except sqlite3.Error:
            context["archive_error"] = True
        else:
            context["history"] = history
            context["chart"] = present_trophy_chart(history.points, daily=not day, day=day)

    return templates.TemplateResponse(
        request=request,
        name="account_trophies.html",
        context=context,
        headers={"Cache-Control": "no-store"},
    )


@local_pages.get("/ranked", response_class=HTMLResponse, name="local_ranked_history")
@player_pages.get("/ranked", response_class=HTMLResponse)
@public_stats.get("/ranked", response_class=HTMLResponse, name="public_ranked_history")
async def ranked_history(
    request: Request,
    period: str = "all",
    brawler: str = "",
    mode: str = "",
    map_name: str = Query("", alias="map"),
    comparison_sort: str = "volume",
    teammate: str = "",
    page: int = 1,
):
    try:
        if withdrawn(teammate):
            raise HTTPException(404, "Profil indisponible.", headers=NO_STORE)
    except ConfigurationError:
        pass  # Le filtre invalide est traité par le rapport.
    filters = RankedFilters(
        period=period if period in RANKED_PERIODS else "all",
        brawler=brawler.strip(),
        mode=mode.strip(),
        map_name=map_name.strip(),
        teammate=teammate,
    )
    if comparison_sort not in COMPARISON_SORTS:
        comparison_sort = "volume"
    context = {
        "battles": [],
        "report": None,
        "config_error": None,
        "archive_error": False,
        "filters": filters,
        "rush_day": request_day(request, filters.period),
        "period_options": {key: label for key, (label, _) in RANKED_PERIODS.items()},
        "comparison_sort": comparison_sort,
        "comparison_sorts": COMPARISON_SORTS,
    }
    scope = request.state.player_scope
    player_tag = scope.tag
    enabled = ranked_v3_enabled()
    context["ranked_classic"] = enabled
    if enabled and request.query_params.get("view") != "classic" and not teammate:
        if player_tag is None:
            context["config_error"] = scope.config_error
        else:
            try:
                context.update(await asyncio.to_thread(
                    ranked_dashboard, request.app.state.collector.archive_path, player_tag,
                    filters, dict(request.query_params), context["rush_day"], page,
                ))
                latest = request.app.state.collector.latest(player_tag)
                context["player_name"] = latest.profile.get("name") if latest and latest.profile else None
                context["mode_icons"] = MODE_ICONS
            except (sqlite3.Error, OSError):
                context["archive_error"] = True
        return templates.TemplateResponse(
            request=request, name="ranked_v3.html", context=context, headers={"Cache-Control": "no-store"},
        )
    if player_tag is None:
        context["config_error"] = scope.config_error
    else:
        try:
            report = await asyncio.to_thread(
                read_ranked_report,
                request.app.state.collector.archive_path,
                player_tag,
                filters,
                comparison_sort=comparison_sort,
                page=page, day=context["rush_day"],
            )
        except sqlite3.Error:
            context["archive_error"] = True
        else:
            context["report"] = report
            context["chart"] = present_trophy_chart(
                report.history.points, breaks=report.history.season_breaks, day=context["rush_day"]
            )
            context["mode_icons"] = MODE_ICONS
            context["ranked_previews"] = {
                (row.mode, row.name): find_map_preview(row.name, row.map_ids) for row in report.map_rows if filters.mode
            }
            context["map_options"] = {name: name for name in report.maps}
            context["battles"] = present_battles(
                report.recent, player_tag, limit=RANKED_HISTORY_LIMIT, show_rank=False,
                zone=context["rush_day"].zone if context["rush_day"] else PARIS
            )

    return templates.TemplateResponse(
        request=request,
        name="ranked.html",
        context=context,
        headers={"Cache-Control": "no-store"},
    )


def _trophy_map_filters(
    period: str, mode: str, brawler: str, showdown_format: str, map_name: str = ""
) -> TrophyMapFilters:
    return TrophyMapFilters(
        period=period if period in TROPHY_MAP_PERIODS else "all",
        mode=mode.strip(),
        brawler=brawler.strip(),
        showdown_format=showdown_format if showdown_format in SURVIVOR_FORMATS else "",
        map_name=map_name.strip(),
    )


async def _trophy_map_context(request: Request, filters: TrophyMapFilters, *, index=False) -> dict:
    context = {
        "report": None,
        "config_error": None,
        "archive_error": False,
        "filters": filters,
        "rush_day": request_day(request, filters.period),
        "period_options": {key: label for key, (label, _) in TROPHY_MAP_PERIODS.items()},
        "format_options": SURVIVOR_FORMATS,
        "period_options_pairs": TROPHY_MAP_PERIODS,
    }
    scope = request.state.player_scope
    player_tag = scope.tag
    if player_tag is None:
        context["config_error"] = scope.config_error
    else:
        try:
            path = request.app.state.collector.archive_path
            if index:
                context["report"] = await asyncio.to_thread(read_mode_index, path, player_tag, filters, day=context["rush_day"])
                return context
            report = await asyncio.to_thread(read_trophy_map_report, path, player_tag, filters, day=context["rush_day"])
        except sqlite3.Error:
            context["archive_error"] = True
        else:
            context["report"] = report
            context["map_preview"] = find_map_preview(report.selected_map, report.selected_map_ids)
    return context


@local_pages.get("/cartes", response_class=HTMLResponse, name="local_trophy_maps")
@player_pages.get("/cartes", response_class=HTMLResponse)
@public_stats.get("/cartes", response_class=HTMLResponse, name="public_trophy_maps")
async def trophy_maps(
    request: Request,
    period: str = "all",
    mode: str = "",
    brawler: str = "",
    showdown_format: str = Query("", alias="format"),
    map_name: str = Query("", alias="map"),
):
    filters = _trophy_map_filters(period, mode, brawler, showdown_format, map_name)
    context = await _trophy_map_context(request, filters)
    if templates.env.globals["ux_v2"] and context["report"]:
        context["map_previews"] = {
            row.name: find_map_preview(row.name, row.map_ids) for row in context["report"].maps
        }

    return templates.TemplateResponse(
        request=request, name="trophy_maps.html", context=context, headers={"Cache-Control": "no-store"}
    )


@local_pages.get("/modes", response_class=HTMLResponse, name="local_trophy_modes")
@player_pages.get("/modes", response_class=HTMLResponse)
@public_stats.get("/modes", response_class=HTMLResponse, name="public_trophy_modes")
async def trophy_modes(request: Request, period: str = "all", brawler: str = "",
                       showdown_format: str = Query("", alias="format")):
    filters = _trophy_map_filters(period, "", brawler, showdown_format)
    context = await _trophy_map_context(request, filters, index=True)
    return templates.TemplateResponse(
        request=request, name="trophy_modes.html", context=context, headers={"Cache-Control": "no-store"}
    )


async def _trophy_mode_response(request: Request, filters: TrophyMapFilters, *, map_detail: bool = False):
    context = await _trophy_map_context(request, filters)
    report = context["report"]
    mode_label = report.modes.get(filters.mode) if report is not None else None
    title = "Carte à trophées" if map_detail else mode_label or "Mode à trophées"
    not_found = None
    if report is not None:
        if context["rush_day"] and (mode_label is None or (map_detail and not report.selected_map_exists)):
            # Le filtre journalier n’a lu que les matchs de la journée. Garder les filtres accessibles.
            mode_label = mode_label or "Mode à trophées"
            title = filters.map_name if map_detail else mode_label
        elif mode_label is None:
            not_found = "Aucune partie archivée dans ce mode."
        elif map_detail:
            if report.selected_map_exists:
                title = report.selected_map
            else:
                not_found = "Aucune partie archivée sur cette carte dans ce mode."
        else:
            context["map_previews"] = {row.name: find_map_preview(row.name, row.map_ids) for row in report.maps}
    context.update(page_title=title, mode_label=mode_label, map_detail=map_detail, not_found=not_found)
    return templates.TemplateResponse(
        request=request, name="trophy_mode.html", context=context,
        status_code=404 if not_found else 200, headers={"Cache-Control": "no-store"},
    )


@local_pages.get("/modes/{mode}", response_class=HTMLResponse, name="local_trophy_mode")
@player_pages.get("/modes/{mode}", response_class=HTMLResponse)
@public_stats.get("/modes/{mode}", response_class=HTMLResponse, name="public_trophy_mode")
async def trophy_mode(
    request: Request,
    mode: str,
    period: str = "all",
    brawler: str = "",
    showdown_format: str = Query("", alias="format"),
):
    filters = _trophy_map_filters(period, mode, brawler, showdown_format if mode == "showdown" else "")
    return await _trophy_mode_response(request, filters)


@local_pages.get("/modes/{mode}/carte", response_class=HTMLResponse, name="local_trophy_mode_map")
@player_pages.get("/modes/{mode}/carte", response_class=HTMLResponse)
@public_stats.get("/modes/{mode}/carte", response_class=HTMLResponse, name="public_trophy_mode_map")
async def trophy_mode_map(
    request: Request,
    mode: str,
    period: str = "all",
    brawler: str = "",
    showdown_format: str = Query("", alias="format"),
    map_name: str = Query("", alias="map"),
):
    filters = _trophy_map_filters(period, mode, brawler, showdown_format if mode == "showdown" else "", map_name)
    return await _trophy_mode_response(request, filters, map_detail=True)


@app.get("/community-meta", response_class=HTMLResponse)
def community_meta_page(request: Request):
    if not community_meta_enabled():
        raise HTTPException(404, "Page introuvable.", headers=NO_STORE)
    params = request.query_params
    period = params.get("period", "7")
    mode, arena, brawler = (params.get(k, "") for k in ("mode", "map", "brawler"))
    tier = params.get("tier", "")
    if (period not in community_meta.PERIODS or tier not in community_meta.TIERS
            or len(mode) > 64 or len(arena) > 305 or len(brawler) > 10):
        raise HTTPException(400, "Filtres invalides.", headers=NO_STORE)
    path = request.app.state.collector.archive_path
    scope = account_player(request)
    tag = scope.tag if scope and not withdrawn(scope.tag) else None
    now = datetime.now(timezone.utc)
    try:
        snapshot = community_meta.cache.read(path, now)
    except (sqlite3.Error, OSError):
        snapshot = None
    rotations = map_center.view(map_center.cache_path(path), now.timestamp())
    context = community_meta.page(snapshot, rotations, period, mode, arena, brawler, tag, tier)
    if (tag and mode in community_meta.SUPPORTED_MODES and snapshot is not None
            and any(row.personal.total for row in context["analysis"]["rows"])):
        personal_mode = "showdown" if mode in SHOWDOWN_FORMATS else mode
        query = {"brawler": brawler}
        route = "trophy_mode"
        if context["place_name"] and not context["analysis"]["fallback"]:
            query["map"] = context["place_name"]
            route = "trophy_mode_map"
        if period in ("7", "30"):
            query["period"] = period
        if mode in SHOWDOWN_FORMATS:
            query["format"] = SHOWDOWN_FORMATS[mode]
        url = request.url_for(route, mode=personal_mode).path
        context["personal_url"] = f"{url}?{urlencode(query)}"
    return templates.TemplateResponse(
        request=request, name="community_meta.html", context=context,
        headers={"Cache-Control": "private, no-store"},
    )


@app.get("/map-center", response_class=HTMLResponse)
def map_center_page(request: Request):
    archive = request.app.state.collector.archive_path
    now = datetime.now(timezone.utc)
    context = map_center.view(map_center.cache_path(archive), now.timestamp())
    if community_meta_enabled() and (cards := community_meta.live_cards(context)):
        try:
            snapshot = community_meta.cache.read(archive, now)
            community_meta.attach_choices(cards, community_meta.Rankings(snapshot, "7"))
        except (sqlite3.Error, OSError):
            context["meta_unavailable"] = True
    return templates.TemplateResponse(
        request=request, name="map_center.html", headers={"Cache-Control": "private, no-store"},
        context=context,
    )


@app.get("/map-center/cartes/{key}", response_class=HTMLResponse)
def map_center_card(request: Request, key: str):
    if len(key) > 75:
        raise HTTPException(404, "Carte indisponible.", headers=NO_STORE)
    path = map_center.cache_path(request.app.state.collector.archive_path)
    context = map_center.view(path, datetime.now(timezone.utc).timestamp(), key)
    cards = context["cards"]
    if not cards:
        raise HTTPException(404, "Carte absente du dernier instantané.", headers=NO_STORE)

    card = cards[-1] if cards[0]["status"] == "expired" else cards[0]
    scope = account_player(request)
    context.update(card=card, personal_links=bool(scope and scope.tag and not withdrawn(scope.tag)))
    if card["mode"] in community_meta.SUPPORTED_MODES:
        context["meta_map"] = community_meta.arena_key(card["map_id"], card["name"])
    if card["mode"] in TROPHY_MODES:
        mode = "showdown" if card["mode"] in SHOWDOWN_FORMATS else card["mode"]
        params = {"format": SHOWDOWN_FORMATS[card["mode"]]} if card["mode"] in SHOWDOWN_FORMATS else {}
        url = request.url_for("trophy_mode", mode=mode).path
        context["trophy_mode_url"] = f"{url}?{urlencode(params)}" if params else url
    return templates.TemplateResponse(
        request=request, name="map_center_card.html", context=context, headers=NO_STORE,
    )


@app.get("/cartes/apercu/{image_id}.webp")
def trophy_map_image(image_id: int):
    image = read_map_preview(image_id)
    if image is None:
        raise HTTPException(status_code=404, detail="Aperçu de carte indisponible.")
    return Response(image, media_type="image/webp", headers={"Cache-Control": "public, max-age=3600"})


def _skin_filters(q: str = "", brawler: str = "", rarity: str = "", collection: bool = False) -> dict[str, str]:
    filters = {"q": q.strip(), "brawler": brawler.strip(), "rarity": rarity.strip()}
    if collection:
        filters["collection"] = "1"
    return filters


@local_pages.get("/skins", response_class=HTMLResponse, name="local_skin_catalog_page")
@app.get("/skins", response_class=HTMLResponse)
def skin_catalog_page(request: Request, page: int = 1, filters: dict[str, str] = Depends(_skin_filters)):
    statuses = {}
    collection_error = None
    scope = getattr(request.state, "player_scope", None)
    if scope is None:
        account_scope = account_player(request)
        if account_scope is not None and account_scope.tag is not None and not withdrawn(account_scope.tag):
            scope = request.state.player_scope = account_scope
    show_collection = scope is not None
    if show_collection:
        collection_error = scope.config_error
        if scope.tag is not None:
            try:
                statuses = read_skin_collection(
                    request.app.state.collector.archive_path, scope.tag, account_id=scope.account_id,
                )
            except sqlite3.Error:
                collection_error = "La collection de skins est indisponible."
    else:
        filters.pop("collection", None)

    return templates.TemplateResponse(
        request=request,
        name="skins.html",
        context={
            "filters": filters,
            "result": search_skins(
                filters["q"], filters["brawler"], filters["rarity"],
                page=page, included_ids=statuses if "collection" in filters else None,
            ),
            "brawler_options": skin_brawler_options(),
            "rarity_options": SKIN_RARITIES,
            "catalog_available": bool(skin_catalog()),
            "images_available": SKIN_IMAGES_PATH.is_file(),
            "skin_statuses": statuses,
            "collection_error": collection_error,
            "show_collection": show_collection,
        },
        headers={"Cache-Control": "no-store"},
    )


def _same_origin_post(request: Request) -> bool:
    origin = request.headers.get("origin")
    fetch_site = request.headers.get("sec-fetch-site")
    return (origin is None or origin == str(request.base_url).rstrip("/")) and fetch_site in (
        None, "same-origin", "none",
    )


async def _scoped_form(request: Request) -> dict[str, str]:
    if request.state.player_scope.account_id is not None:
        fields = await read_account_form(request)
        require_current_player_form(request, fields)
        return fields
    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    if content_type == "application/x-www-form-urlencoded":
        try:
            return {key: values[0] for key, values in parse_qs((await request.body()).decode(), max_num_fields=4).items()}
        except ValueError:
            pass
    return {}


@local_pages.post("/skins/{skin_id}/collection", name="local_update_skin_collection")
@player_pages.post("/skins/{skin_id}/collection")
async def update_skin_collection(
    request: Request, skin_id: int, page: int = 1, filters: dict[str, str] = Depends(_skin_filters),
):
    scope = request.state.player_scope
    if scope.account_id is None and not _same_origin_post(request):
        raise HTTPException(status_code=403, detail="Action refusée depuis une autre origine.")
    if skin_id not in skin_catalog_by_id():
        raise HTTPException(status_code=404, detail="Skin introuvable dans le catalogue.")
    if scope.tag is None:
        raise HTTPException(status_code=422, detail=scope.config_error)
    action = (await _scoped_form(request)).get("action")
    if action not in ("add", "remove"):
        raise HTTPException(status_code=422, detail="Action de collection inconnue.")

    session_token = current_session(request).token if scope.account_id is not None else None
    try:
        await asyncio.to_thread(
            set_manual_skin, request.app.state.collector.archive_path, scope.tag, skin_id,
            owned=action == "add", account_id=scope.account_id, session_token=session_token,
        )
    except AccountScopeExpired as error:
        raise HTTPException(409, str(error), headers=NO_STORE) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="La collection locale de skins est indisponible.") from None

    query = urlencode({**filters, "page": page})
    anchor = "skin-results" if action == "remove" and "collection" in filters else f"skin-{skin_id}"
    return RedirectResponse(
        f"{player_path(request, 'skin_catalog_page')}?{query}#{anchor}",
        status_code=303,
        headers={"Cache-Control": "no-store"},
    )


@app.get("/skins/illustration/{skin_id}.webp")
def skin_image(skin_id: int):
    image = read_skin_image(skin_id)
    if image is None:
        raise HTTPException(status_code=404, detail="Illustration du skin indisponible.")
    return Response(image, media_type="image/webp", headers={"Cache-Control": "public, max-age=3600"})


def _roster_params(query: str, sort: str) -> dict[str, str]:
    params = {}
    if query.strip():
        params["q"] = query.strip()
    if sort in BRAWLER_SORT_OPTIONS and sort != "trophies":
        params["sort"] = sort
    return params


async def _cached_profile(
    request: Request, *, require_token: bool = True
) -> tuple[str | None, dict | None, str | None]:
    scope = request.state.player_scope
    player_tag = scope.tag
    if player_tag is None:
        return None, None, scope.config_error
    collector = request.app.state.collector
    if scope.account_id is None and require_token:
        try:
            Settings.load(player_tag=player_tag)
        except ConfigurationError as error:
            return None, None, str(error)
    result = await collector.profile_result(player_tag)
    if result is None and scope.account_id is not None:
        try:
            settings = Settings.load(player_tag=player_tag)
        except ConfigurationError as error:
            return player_tag, None, str(error)
        result = await collector.collect_recent(settings)
    if result is None:
        return player_tag, None, None
    return player_tag, result.profile, result.profile_error


def _brawler_from_profile(profile: dict | None, brawler_id: int) -> dict | None:
    if profile is None:
        return None
    return next((entry for entry in present_brawlers(profile) if entry["id"] == brawler_id), None)


def _known_prestige(brawler: dict | None, archived: BrawlerTrophyObservations | None) -> int | None:
    cached = brawler["prestige"] if brawler is not None else None
    if cached is not None and cached >= 0:
        return cached
    return archived.last_known.prestige if archived is not None and archived.last_known is not None else None


def _read_goal_state(
    path: Path, player_tag: str, brawler_id: int, *, with_timeline: bool = False, account_id: int | None = None,
) -> tuple[PrestigeGoal | None, BrawlerTrophyObservations | None]:
    goals = read_prestige_goals(path, player_tag, brawler_id=brawler_id, account_id=account_id)
    if goals and with_timeline:
        observations = read_brawler_trophy_timelines(path, player_tag, (brawler_id,))
    else:
        observations = read_brawler_trophy_observations(path, player_tag, brawler_id)
    return (goals[0] if goals else None), observations.get(brawler_id)


def _goal_progress(
    goal: PrestigeGoal,
    brawler: dict | None,
    archived: BrawlerTrophyObservations | None,
    current_prestige: int | None,
) -> PrestigeGoalProgress | None:
    observation = archived.latest if archived is not None else None
    if brawler is not None:
        observation = BrawlerTrophyObservation(brawler["trophies"], brawler["prestige"])
    previous = None
    if archived is not None:
        previous = archived.previous_known if observation == archived.last_known else archived.last_known
    return calculate_goal_progress(goal, observation, current_prestige=current_prestige, previous=previous)


@local_pages.get("/objectifs", response_class=HTMLResponse, name="local_prestige_goals")
@player_pages.get("/objectifs", response_class=HTMLResponse)
async def prestige_goals(request: Request):
    context = {"goals": [], "config_error": None, "archive_error": False}
    scope = request.state.player_scope
    player_tag = scope.tag
    if player_tag is None:
        context["config_error"] = scope.config_error
    else:
        collector = request.app.state.collector
        try:
            goals = await asyncio.to_thread(
                read_prestige_goals, collector.archive_path, player_tag, account_id=scope.account_id,
            )
            if goals:
                archived_by_id = await asyncio.to_thread(
                    read_brawler_trophy_timelines, collector.archive_path, player_tag,
                    tuple(goal.brawler_id for goal in goals),
                )
                result = collector.latest(player_tag)
                profile = result.profile if result is not None else None
                brawlers = {item["id"]: item for item in present_brawlers(profile or {})}
                now = datetime.now(timezone.utc)
                for goal in goals:
                    brawler = brawlers.get(goal.brawler_id)
                    archived = archived_by_id.get(goal.brawler_id)
                    current = _known_prestige(brawler, archived)
                    name = brawler["name"] if brawler and brawler["name"] != "—" else goal.brawler_name
                    history = calculate_goal_history(archived.timeline if archived is not None else (), now=now)
                    context["goals"].append({
                        "goal": goal, "name": brawler_display_name(goal.brawler_id, name),
                        "current": current, "reached": goal.is_reached(current),
                        "progress": _goal_progress(goal, brawler, archived, current),
                        "variation": history.variation,
                    })
                reached = sum(item["reached"] for item in context["goals"])
                context["summary"] = {"reached": reached, "total": len(goals), "percent": 100 * reached // len(goals)}
        except sqlite3.Error:
            context["archive_error"] = True

    return templates.TemplateResponse(
        request=request, name="goals.html", context=context, headers={"Cache-Control": "no-store"}
    )


def _goal_error(request: Request, brawler_id: int, message: str, status_code: int) -> HTMLResponse:
    back_url = player_path(request, "brawler_roster")
    if status_code != 404:
        back_url = player_path(request, "brawler_detail", brawler_id=brawler_id) + "#objectif-prestige"
    return templates.TemplateResponse(
        request=request,
        name="goals.html",
        context={"action_error": message, "back_url": back_url, "back_to_roster": status_code == 404},
        status_code=status_code,
        headers={"Cache-Control": "no-store"},
    )


@local_pages.post("/objectifs/{brawler_id}", response_class=HTMLResponse, name="local_update_prestige_goal")
@player_pages.post("/objectifs/{brawler_id}", response_class=HTMLResponse)
async def update_prestige_goal(request: Request, brawler_id: int):
    scope = request.state.player_scope
    if scope.account_id is None and not _same_origin_post(request):
        return _goal_error(request, brawler_id, "Action refusée depuis une autre origine.", 403)
    if not 1 <= brawler_id <= SQLITE_MAX_INTEGER:
        return _goal_error(request, brawler_id, "Brawler introuvable.", 404)
    player_tag = scope.tag
    if player_tag is None:
        return _goal_error(request, brawler_id, scope.config_error, 422)
    form = await _scoped_form(request)

    collector = request.app.state.collector
    path = collector.archive_path
    action = form.get("action", "save")
    saved = RedirectResponse(
        player_path(request, "prestige_goals"), status_code=303, headers={"Cache-Control": "no-store"}
    )

    session_token = current_session(request).token if scope.account_id is not None else None
    try:
        if action == "remove":
            await asyncio.to_thread(
                remove_prestige_goal, path, player_tag, brawler_id, account_id=scope.account_id, session_token=session_token,
            )
            return saved
        if action != "save":
            return _goal_error(request, brawler_id, "Action inconnue.", 422)

        raw_target = form.get("target_prestige", "").strip()
        target = int(raw_target) if raw_target.isascii() and raw_target.isdecimal() and len(raw_target) <= 19 else 0
        if not 1 <= target <= SQLITE_MAX_INTEGER:
            return _goal_error(request, brawler_id, "Saisis un prestige cible entier positif.", 422)

        goal, archived = await asyncio.to_thread(
            _read_goal_state, path, player_tag, brawler_id, account_id=scope.account_id,
        )
        result = collector.latest(player_tag)
        brawler = _brawler_from_profile(result.profile if result is not None else None, brawler_id)
        if brawler is None and goal is None:
            return _goal_error(request, brawler_id, "Brawler introuvable pour ce joueur.", 404)
        if goal is not None and goal.target_prestige == target:
            return saved
        current = _known_prestige(brawler, archived)
        if current is not None and target <= current:
            return _goal_error(request, brawler_id, f"Choisis le prestige {current + 1} ou un palier supérieur.", 422)

        name = brawler["name"] if brawler and brawler["name"] != "—" else (goal.brawler_name if goal else "")
        await asyncio.to_thread(
            save_prestige_goal, path, player_tag, brawler_id, name, target,
            account_id=scope.account_id, session_token=session_token,
        )
    except AccountScopeExpired as error:
        raise HTTPException(409, str(error), headers=NO_STORE) from None
    except sqlite3.Error:
        return _goal_error(request, brawler_id, "L’archive des objectifs n’est pas accessible.", 503)
    return saved


def _brawler_roster_path(request: Request, searched_tag: str | None) -> str:
    if searched_tag is not None:
        return request.url_for("searched_brawler_roster", tag=searched_tag[1:]).path
    return player_path(request, "brawler_roster")


async def _brawler_roster_response(
    request: Request, q: str, sort: str, *, lookup: tuple[str, CollectionResult] | None = None,
):
    list_params = _roster_params(q, sort)
    query = list_params.get("q", "")
    sort = list_params.get("sort", "trophies")
    collector = request.app.state.collector
    searched_tag = None
    if lookup is None:
        player_tag, profile, profile_error = await _cached_profile(request)
    else:
        searched_tag, result = lookup
        player_tag, profile, profile_error = searched_tag, result.profile, result.profile_error
    progress_by_id = {}
    progress_error = False
    if profile is not None and player_tag is not None:
        try:
            progress_by_id = await asyncio.to_thread(read_brawler_progress, collector.archive_path, player_tag)
        except sqlite3.Error:
            progress_error = True

    brawlers = (
        present_brawlers(profile, query=query, sort=sort, progress_by_id=progress_by_id)
        if profile is not None else []
    )

    return templates.TemplateResponse(
        request=request,
        name="brawlers.html",
        context={
            "profile": present_profile(profile) if profile is not None else None,
            "profile_error": profile_error,
            "progress_error": progress_error,
            "brawlers": brawlers,
            "query": query,
            "sort": sort,
            "list_params": list_params,
            "sort_options": BRAWLER_SORT_OPTIONS,
            "searched_tag": searched_tag,
            "roster_path": _brawler_roster_path(request, searched_tag),
            "brawler_rarity": brawler_rarity,
            "loadouts": brawler_equipment(profile) if templates.env.globals["ux_v2"] else {},
        },
        headers={"Cache-Control": "no-store"},
    )


@local_pages.get("/brawlers", response_class=HTMLResponse, name="local_brawler_roster")
@player_pages.get("/brawlers", response_class=HTMLResponse)
async def brawler_roster(request: Request, q: str = "", sort: str = "trophies"):
    return await _brawler_roster_response(request, q, sort)


@app.get("/joueurs/{tag}/brawlers", response_class=HTMLResponse)
async def searched_brawler_roster(request: Request, tag: str, q: str = "", sort: str = "trophies"):
    lookup = await _lookup_player(request, tag)
    if isinstance(lookup, Response):
        return lookup
    return await _brawler_roster_response(request, q, sort, lookup=lookup)


@local_pages.get("/brawlers/{brawler_id}", response_class=HTMLResponse, name="local_brawler_detail")
@player_pages.get("/brawlers/{brawler_id}", response_class=HTMLResponse)
async def brawler_detail(
    request: Request, brawler_id: str, q: str = "", sort: str = "trophies", period: str = "7", view: str = ""
):
    return await _brawler_detail_response(request, brawler_id, q, sort, period, view)


@app.get("/joueurs/{tag}/brawlers/{brawler_id}", response_class=HTMLResponse)
async def searched_brawler_detail(
    request: Request, tag: str, brawler_id: str, q: str = "", sort: str = "trophies", period: str = "7",
):
    if period in DAILY:
        player = _searched_tag(request, tag)
        if isinstance(player, Response):
            return player
        if tag != player[1:]:
            return RedirectResponse(canonical_player_path(request, player), status_code=303, headers=NO_STORE)
        return await _brawler_detail_response(request, brawler_id, q, sort, period, archive_tag=player)
    lookup = await _lookup_player(request, tag)
    if isinstance(lookup, Response):
        return lookup
    return await _brawler_detail_response(request, brawler_id, q, sort, period, lookup=lookup)


async def _brawler_detail_response(
    request: Request, brawler_id: str, q: str, sort: str, period: str, view: str = "",
    *, lookup: tuple[str, CollectionResult] | None = None, archive_tag: str | None = None,
):
    day = request_day(request, period)
    searched_tag = lookup[0] if lookup is not None else archive_tag
    list_params = _roster_params(q, sort)
    roster_url = _brawler_roster_path(request, searched_tag)
    if list_params:
        roster_url += "?" + urlencode(list_params)
    context = {"roster_url": roster_url, "list_params": list_params, "searched_tag": searched_tag}
    period = period if period in TROPHY_PERIODS else "7"
    collector = request.app.state.collector

    try:
        selected_id = int(brawler_id)
    except ValueError:
        selected_id = 0

    player_tag, profile, profile_error = None, None, None
    goal, archived, goal_error = None, None, False
    valid_id = 1 <= selected_id <= SQLITE_MAX_INTEGER
    if valid_id:
        if searched_tag is None:
            if day:
                player_tag = request.state.player_scope.tag
            else:
                player_tag, profile, profile_error = await _cached_profile(request, require_token=False)
            if player_tag is not None:
                try:
                    goal, archived = await asyncio.to_thread(
                        _read_goal_state, collector.archive_path, player_tag, selected_id,
                        with_timeline=view == "cumul", account_id=request.state.player_scope.account_id,
                    )
                except sqlite3.Error:
                    goal_error = True
        else:
            player_tag = searched_tag
            if lookup:
                _, result = lookup
                profile, profile_error = result.profile, result.profile_error
            try:
                observations = await asyncio.to_thread(
                    read_brawler_trophy_observations, collector.archive_path, player_tag, selected_id,
                )
                archived = observations.get(selected_id)
            except sqlite3.Error:
                pass  # Le profil peut encore fournir le prestige.

    brawler = _brawler_from_profile(profile, selected_id)
    if day and archived:
        brawler = present_brawlers({"brawlers": [{"id": selected_id, "name": archived.brawler_name,
                                                   "trophies": archived.latest.trophies}]})[0]
    current_prestige = _known_prestige(brawler, archived)
    goal_progress = _goal_progress(goal, brawler, archived, current_prestige) if goal is not None else None
    if brawler is None and goal is not None:
        brawler = present_brawlers({"brawlers": [{"id": selected_id, "name": goal.brawler_name}]})[0]
    if brawler is None:
        profile_unavailable = valid_id and profile is None
        return templates.TemplateResponse(
            request=request,
            name="brawler_unavailable.html",
            context={
                **context,
                "profile_unavailable": profile_unavailable,
                "profile_error": profile_error,
                "catalog_brawler_id": selected_id if str(selected_id) in brawler_catalog() else None,
            },
            status_code=503 if profile_unavailable else 404,
            headers={"Cache-Control": "no-store"},
        )

    brawler["prestige"] = current_prestige
    minimum_goal = (current_prestige or 0) + 1
    target_goal = minimum_goal if current_prestige is not None else None
    if goal is not None and goal.target_prestige >= minimum_goal:
        target_goal = goal.target_prestige

    cumulative_view = goal is not None and view == "cumul"
    days = TROPHY_PERIODS[period][1]
    history_error, battles_error = False, False
    history: BrawlerHistory | PrestigeGoalHistory
    if cumulative_view:
        timeline = archived.timeline if archived is not None else ()
        history = await asyncio.to_thread(calculate_goal_history, timeline, days=days, day=day)
        chart = present_trophy_chart(history.points, target_trophies=goal.target_trophies, day=day)
    else:
        history = BrawlerHistory()
        try:
            history = await asyncio.to_thread(read_brawler_history, collector.archive_path, player_tag, selected_id, days=days, day=day)
        except sqlite3.Error:
            history_error = True
        chart = present_trophy_chart(history.points, day=day)
    trophy_battle_count, items = None, []
    try:
        trophy_battle_count, items = await asyncio.to_thread(
            read_brawler_battle_summary, collector.archive_path, player_tag, selected_id, brawler["name"],
            window=day.window if day else None,
        )
    except (sqlite3.Error, OSError, ValueError):
        battles_error = True

    return templates.TemplateResponse(
        request=request,
        name="brawler_detail.html",
        context={
            **context,
            "brawler": brawler,
            "recent": BattleResults.from_counts(Counter(
                battle_outcome(item["battle"], item.get("event")) for item in items
            )) if templates.env.globals["ux_v2"] else None,
            "loadouts": brawler_equipment(profile) if templates.env.globals["ux_v2"] else {},
            "brawler_name": brawler_display_name(selected_id, brawler["name"]),
            "period": period,
            "periods": TROPHY_PERIODS,
            "rush_day": day,
            "history": history,
            "chart": chart,
            "cumulative_view": cumulative_view,
            "history_error": history_error,
            "trophy_battle_count": trophy_battle_count,
            "battles": present_battles(items, player_tag, limit=BRAWLER_HISTORY_LIMIT, zone=day.zone if day else PARIS),
            "battle_history_limit": BRAWLER_HISTORY_LIMIT,
            "battles_error": battles_error,
            "goal": goal,
            "goal_error": goal_error,
            "minimum_goal": minimum_goal,
            "target_goal": target_goal,
            "goal_reached": goal is not None and goal.is_reached(current_prestige),
            "goal_progress": goal_progress,
        },
        headers={"Cache-Control": "no-store"},
    )


app.include_router(discord_router)
app.include_router(local_pages)
player_pages.include_router(play_session_router(templates))
app.include_router(player_pages)
app.include_router(public_stats)
app.include_router(seo_router(templates))
app.include_router(legal_router(templates))
app.include_router(club_router(templates))
app.include_router(weekly_router(templates))
app.include_router(account_router(templates))
app.include_router(settings_router(templates))

app.include_router(admin_router(templates))
app.include_router(esport_router(templates))
app.include_router(studio_router(templates, STUDIO_HEADERS))
app.include_router(broadcast_router(templates))
