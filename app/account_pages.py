"""Formulaires de compte et cookies des sessions Brawliprout."""

import asyncio
import hmac
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app import accounts
from app.config import ConfigurationError, force_secure_cookies, normalize_tag

SESSION_COOKIE = "brawliprout_session"
FORM_COOKIE = "brawliprout_csrf"
NO_STORE = {"Cache-Control": "no-store"}
FORM_EXPIRED = "Ce formulaire a expiré. Recharge la page et réessaie."
ACCOUNT_UNAVAILABLE = "Les comptes Brawliprout sont momentanément indisponibles."


@dataclass(frozen=True)
class AccountSession:
    account: accounts.Account
    token: str = field(repr=False)

    @property
    def csrf_token(self) -> str:
        return _session_csrf(self.token)


def _session_csrf(token: str) -> str:
    return hmac.digest(token.encode("ascii"), b"brawliprout:csrf", "sha256").hex()


def _secure(request: Request) -> bool:
    return request.url.scheme == "https" or force_secure_cookies()


def _cookie_name(name: str, secure: bool) -> str:
    return "__Host-" + name if secure else name


def _read_cookie(request: Request, name: str) -> str:
    if name not in request.cookies and "__Host-" + name not in request.cookies:
        return ""
    token = request.cookies.get(_cookie_name(name, _secure(request)), "")
    return token if accounts.valid_token(token) else ""


def _set_cookie(request: Request, response: Response, name: str, token: str, max_age: int) -> None:
    # Une durée nulle supprime le cookie avec les mêmes attributs et le même chemin.
    secure = _secure(request)
    response.set_cookie(
        _cookie_name(name, secure), token, max_age=max_age,
        path="/", httponly=True, samesite="lax", secure=secure,
    )


def _archive_path(request: Request) -> Path:
    return request.app.state.collector.archive_path


def current_session(request: Request) -> AccountSession | None:
    if not hasattr(request.state, "account_session"):
        request.state.account_session = _read_session(request)
    return request.state.account_session


def _read_session(request: Request) -> AccountSession | None:
    token = _read_cookie(request, SESSION_COOKIE)
    if not token:
        return None
    try:
        account = accounts.read_account(_archive_path(request), token)
    except sqlite3.Error:
        return None  # Les pages publiques restent accessibles si la base est indisponible.
    return AccountSession(account, token) if account is not None else None


async def read_account_form(request: Request) -> dict[str, str]:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/x-www-form-urlencoded":
        raise HTTPException(415, "Format de formulaire indisponible.", headers=NO_STORE)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 4096:
            raise HTTPException(413, "Le formulaire est trop volumineux.", headers=NO_STORE)
        body.extend(chunk)
    try:
        fields = parse_qs(body.decode("utf-8"), keep_blank_values=True, max_num_fields=6, errors="strict")
    except ValueError:
        raise HTTPException(400, "Formulaire invalide.", headers=NO_STORE) from None
    return {name: values[0] for name, values in fields.items() if len(values) == 1}


def _csrf_matches(fields: dict[str, str], expected: str) -> bool:
    submitted = fields.get("csrf_token", "")
    return bool(expected) and submitted.isascii() and hmac.compare_digest(submitted, expected)


def require_csrf(fields: dict[str, str], expected: str) -> None:
    if not _csrf_matches(fields, expected):
        raise HTTPException(403, FORM_EXPIRED, headers=NO_STORE)


def _return_tag(value: str) -> str | None:
    try:
        return normalize_tag(value)
    except ConfigurationError:
        return None


def _after_auth(request: Request, tag: str | None = None, *, dashboard: bool = False) -> RedirectResponse:
    if tag:
        path = request.url_for("searched_player_profile", tag=tag[1:]).path
    else:
        path = request.url_for("dashboard" if dashboard else "home").path
    return RedirectResponse(path, status_code=303, headers=NO_STORE)


def account_router(templates: Jinja2Templates) -> APIRouter:
    router = APIRouter()

    def account_form(request: Request, fields: dict[str, str], *, register: bool) -> Response:
        return_tag = _return_tag(fields.get("joueur", request.query_params.get("joueur", "")))
        return_dashboard = fields.get("retour", request.query_params.get("retour")) == "profil"
        if current_session(request) is not None:
            return _after_auth(request, return_tag, dashboard=return_dashboard)

        csrf_cookie = _read_cookie(request, FORM_COOKIE)
        csrf_token = csrf_cookie or accounts.new_token()
        username = fields.get("username", "")
        status, error, retry_after = 200, None, 0
        if request.method == "POST":
            if not _csrf_matches(fields, csrf_cookie):
                status, error = 403, FORM_EXPIRED
            else:
                try:
                    ip = request.client.host if request.client is not None else "local"
                    path = _archive_path(request)
                    retry_after = accounts.reserve_attempt(path, ip, username=None if register else username)
                    if retry_after:
                        status, error = 429, "Trop de tentatives. Réessaie dans quelques minutes."
                    else:
                        password = fields.get("password", "")
                        action = accounts.create_account if register else accounts.authenticate
                        token = action(path, username, password)
                        if token:
                            response = _after_auth(request, return_tag, dashboard=return_dashboard)
                            _set_cookie(request, response, SESSION_COOKIE, token, accounts.SESSION_SECONDS)
                            _set_cookie(request, response, FORM_COOKIE, "", 0)
                            return response
                        status, error = 401, "Pseudo ou mot de passe incorrect."
                except accounts.AccountError as invalid:
                    status, error = 400, str(invalid)
                except sqlite3.Error:
                    status, error = 503, ACCOUNT_UNAVAILABLE

        headers = dict(NO_STORE)
        if retry_after:
            headers["Retry-After"] = str(retry_after)
        response = templates.TemplateResponse(
            request=request,
            name="account_form.html",
            context={
                "register": register, "return_tag": return_tag, "return_dashboard": return_dashboard,
                "csrf_token": csrf_token, "username": username[:32],
                "password_min": accounts.PASSWORD_MIN, "password_max": accounts.PASSWORD_MAX, "error": error,
            },
            status_code=status,
            headers=headers,
        )
        if not csrf_cookie:
            _set_cookie(request, response, FORM_COOKIE, csrf_token, accounts.ATTEMPT_WINDOW_SECONDS)
        return response

    @router.api_route("/connexion", methods=["GET", "POST"], response_class=HTMLResponse)
    async def account_login(request: Request) -> Response:
        fields = await read_account_form(request) if request.method == "POST" else {}
        return await asyncio.to_thread(account_form, request, fields, register=False)

    @router.api_route("/inscription", methods=["GET", "POST"], response_class=HTMLResponse)
    async def account_register(request: Request) -> Response:
        fields = await read_account_form(request) if request.method == "POST" else {}
        return await asyncio.to_thread(account_form, request, fields, register=True)

    @router.post("/deconnexion")
    async def account_logout(request: Request) -> Response:
        token = _read_cookie(request, SESSION_COOKIE)
        response = _after_auth(request)
        if token:
            require_csrf(await read_account_form(request), _session_csrf(token))
            try:
                await asyncio.to_thread(accounts.end_session, _archive_path(request), token)
            except sqlite3.Error:
                raise HTTPException(503, ACCOUNT_UNAVAILABLE, headers=NO_STORE) from None
            _set_cookie(request, response, SESSION_COOKIE, "", 0)
        return response

    return router
