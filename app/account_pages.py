"""Formulaires de compte et cookies des sessions Brawliprout."""

import asyncio
import hmac
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from time import time
from urllib.parse import parse_qs, urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.background import BackgroundTask

from app.brand import site_brand
from app import accounts
from app.config import withdrawn, ConfigurationError, force_secure_cookies, load_email_code_secret, normalize_tag
from app.email_verification import (
    EMAIL_CONTEXT_SECONDS,
    PASSWORD_RESET,
    REGISTRATION,
    EmailCodeDeliveryError,
    EmailCodeRateLimited,
    EmailVerificationError,
    PasswordResetVerification,
    RegistrationEmailVerification,
)
from app.resend_email import ResendEmailSender

SESSION_COOKIE = "brawliprout_session"
FORM_COOKIE = "brawliprout_csrf"
REGISTRATION_COOKIE = "brawliprout_registration"
CHALLENGE_COOKIE = "brawliprout_email_request"
RESET_CONTEXT_COOKIE = "brawliprout_password_reset"
RESET_REQUEST_COOKIE = "brawliprout_reset_request"
NO_STORE = {"Cache-Control": "no-store"}
EMAIL_FORM_HEADERS = {**NO_STORE, "Referrer-Policy": "no-referrer"}
FORM_EXPIRED = "Ce formulaire a expiré. Recharge la page et réessaie."
ACCOUNT_UNAVAILABLE = f"Les comptes {site_brand.name} sont momentanément indisponibles."
EMAIL_UNAVAILABLE = "L’inscription par email est momentanément indisponible. Tu peux toujours te connecter à un compte existant."
RESET_UNAVAILABLE = "La récupération par email est momentanément indisponible. Réessaie plus tard."


@dataclass(frozen=True)
class AccountSession:
    account: accounts.Account
    token: str = field(repr=False)

    @property
    def csrf_token(self) -> str:
        return _session_csrf(self.token)


def _session_csrf(token: str) -> str:
    return hmac.digest(token.encode("ascii"), b"brawliprout:csrf", "sha256").hex()


def _email_form_csrf(context: str, purpose: str) -> str:
    return hmac.digest(context.encode("ascii"), f"brawliprout:{purpose}:csrf".encode(), "sha256").hex() if context else ""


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
        path = _archive_path(request)
        account = accounts.read_account(path, token)
    except sqlite3.Error:
        return None  # Les pages publiques restent accessibles si la base est indisponible.
    if account is None:
        return None
    try:
        accounts.record_session_activity(path, token)
    except sqlite3.Error:
        pass  # Une difficulté à enregistrer l'activité n'annule pas la session.
    return AccountSession(account, token)


async def read_account_form(request: Request, *, max_fields: int = 6) -> dict[str, str]:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/x-www-form-urlencoded":
        raise HTTPException(415, "Format de formulaire indisponible.", headers=NO_STORE)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 4096:
            raise HTTPException(413, "Le formulaire est trop volumineux.", headers=NO_STORE)
        body.extend(chunk)
    try:
        fields = parse_qs(body.decode("utf-8"), keep_blank_values=True, max_num_fields=max_fields, errors="strict")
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
        tag = normalize_tag(value)
        return None if withdrawn(tag) else tag
    except ConfigurationError:
        return None


def _after_auth(request: Request, tag: str | None = None, *, dashboard: bool = False, settings: bool = False) -> RedirectResponse:
    if tag and not withdrawn(tag):
        path = request.url_for("searched_player_profile", tag=tag[1:]).path
    elif settings:
        path = request.url_for("account_settings").path
    else:
        path = request.url_for("dashboard" if dashboard else "home").path
    return RedirectResponse(path, status_code=303, headers=EMAIL_FORM_HEADERS)


def _sign_in(request: Request, response: Response, token: str) -> None:
    _set_cookie(request, response, SESSION_COOKIE, token, accounts.SESSION_SECONDS)
    for name in (FORM_COOKIE, REGISTRATION_COOKIE, CHALLENGE_COOKIE):
        if _read_cookie(request, name):
            _set_cookie(request, response, name, "", 0)


def _clear_account_cookies(request: Request, response: Response) -> None:
    for name in (SESSION_COOKIE, FORM_COOKIE, REGISTRATION_COOKIE, CHALLENGE_COOKIE,
                 RESET_CONTEXT_COOKIE, RESET_REQUEST_COOKIE):
        _set_cookie(request, response, name, "", 0)


def _email_code_form(
    templates: Jinja2Templates, request: Request, fields: dict[str, str], purpose: str,
) -> Response:
    is_reset = purpose == PASSWORD_RESET
    context_name, token_name = (
        (RESET_CONTEXT_COOKIE, RESET_REQUEST_COOKIE) if is_reset else (REGISTRATION_COOKIE, CHALLENGE_COOKIE)
    )
    form_path = request.url_for("account_password_reset" if is_reset else "account_register").path
    context_cookie = _read_cookie(request, context_name)
    context = context_cookie or accounts.new_token()
    request_token = _read_cookie(request, token_name)
    return_tag = None if is_reset else _return_tag(fields.get("joueur", request.query_params.get("joueur", "")))
    challenge = None
    delivery_retry_at = 0

    def render(
        *, status: int = 200, error: str | None = None, retry_after: int = 0,
        send_delay: int = 0, email_available: bool = True,
    ) -> Response:
        now = int(time())
        masked_email = None
        if challenge is not None:
            local, _, domain = challenge.email.rpartition("@")
            masked_email = f"{local[:1]}••••@{domain}"
        headers = dict(EMAIL_FORM_HEADERS)
        if retry_after:
            headers["Retry-After"] = str(retry_after)
        response = templates.TemplateResponse(
            request=request,
            name="email_code_form.html",
            context={
                "csrf_token": _email_form_csrf(context, purpose), "return_tag": return_tag,
                "is_reset": is_reset, "form_path": form_path,
                "masked_email": masked_email, "error": error, "email_available": email_available,
                "server_now": now, "expires_at": challenge.expires_at if challenge else 0,
                "resend_at": max(challenge.resend_at if challenge else 0, delivery_retry_at, now + send_delay),
                "code_available": bool(challenge and (is_reset or challenge.state == "sent") and challenge.expires_at > now),
                "username": fields.get("username", "")[:32],
                "password_min": accounts.PASSWORD_MIN, "password_max": accounts.PASSWORD_MAX,
            },
            status_code=status,
            headers=headers,
        )
        if not context_cookie:
            _set_cookie(request, response, context_name, context, EMAIL_CONTEXT_SECONDS)
        return response

    if request.method == "POST" and not _csrf_matches(fields, _email_form_csrf(context_cookie, purpose)):
        return render(status=403, error=FORM_EXPIRED)
    if not is_reset and current_session(request) is not None:
        return _after_auth(request, return_tag, dashboard=True)

    action = fields.get("action", "")
    if request.method == "POST" and action not in {"send", "resend", "change", "complete"}:
        return render(status=400, error="Commence par demander un code.")

    try:
        load_email_code_secret()
        sender = ResendEmailSender()
        if is_reset:
            service = PasswordResetVerification(_archive_path(request), sender, clock=time)
        else:
            service = RegistrationEmailVerification(_archive_path(request), sender, clock=time)
            delivery_retry_at = int(time()) + service.delivery_retry_after()
        challenge = service.challenge(request_token, context=context)
    except ConfigurationError:
        return render(
            status=503 if request.method == "POST" else 200,
            error=RESET_UNAVAILABLE if is_reset else EMAIL_UNAVAILABLE, email_available=False,
        )
    except (sqlite3.Error, OSError):
        return render(status=503, error=ACCOUNT_UNAVAILABLE, email_available=False)
    if challenge is not None:
        return_tag = _return_tag(challenge.return_tag or "")
    if request.method == "GET":
        if request_token and challenge is None:
            response = render(error="Ta demande a expiré. Saisis ton adresse pour recevoir un nouveau code.")
            _set_cookie(request, response, token_name, "", 0)
            return response
        return render()

    # L'adresse vient de l'ASGI, après traitement des en-têtes par le proxy de confiance.
    ip = request.client.host if request.client is not None else ""
    try:
        if not is_reset and action in {"send", "complete"} and fields.get("age_15") != "yes":
            return render(status=422, error="Il faut confirmer que tu as au moins 15 ans pour créer un compte.")
        if action == "change":
            service.cancel(context)
            path = form_path
            if return_tag:
                path += "?" + urlencode({"joueur": return_tag[1:]})
            response = RedirectResponse(path, status_code=303, headers=EMAIL_FORM_HEADERS)
            _set_cookie(request, response, context_name, accounts.new_token(), EMAIL_CONTEXT_SECONDS)
            _set_cookie(request, response, token_name, "", 0)
            return response

        if action in {"send", "resend"}:
            if action == "send" and challenge is not None:
                return render(status=409, error="Pour utiliser une autre adresse, choisis Modifier l’adresse.")
            if action == "resend" and challenge is None:
                return render(status=409, error="Ta demande a expiré. Saisis ton adresse pour recevoir un nouveau code.")
            address = challenge.email if challenge is not None else fields.get("email", "")
            response = RedirectResponse(form_path, status_code=303, headers=EMAIL_FORM_HEADERS)
            if isinstance(service, PasswordResetVerification):
                pending = service.prepare(address, context=context, ip=ip)
                response.background = BackgroundTask(service.deliver, pending)
                issued = pending.request
            else:
                issued = service.request_code(address, context=context, ip=ip, keep_context=True, return_tag=return_tag)
            _set_cookie(request, response, context_name, context, EMAIL_CONTEXT_SECONDS)
            _set_cookie(request, response, token_name, issued.token, EMAIL_CONTEXT_SECONDS)
            return response

        if challenge is None:
            return render(status=409, error="Ta demande a expiré. Saisis ton adresse pour recevoir un nouveau code.")
        if challenge.expires_at <= time():
            return render(status=410, error="Ce code a expiré. Demande un nouveau code.")
        if not is_reset and challenge.state != "sent":
            return render(status=422, error="Ce code n’est plus actif. Demande un nouveau code.")
        password = fields.get("password", "")
        if password != fields.get("password_confirmation", ""):
            return render(status=400, error="Les mots de passe doivent être identiques.")
        if isinstance(service, PasswordResetVerification):
            reset = service.confirm(request_token, fields.get("code", ""), context=context, ip=ip, password=password)
            if reset.email is not None:
                login_path = request.url_for("account_login").path + "?mot-de-passe=reinitialise"
                response = RedirectResponse(
                    login_path, status_code=303, headers=EMAIL_FORM_HEADERS,
                    background=BackgroundTask(service.notify, reset.email),
                )
                for name in (context_name, token_name, SESSION_COOKIE, FORM_COOKIE):
                    _set_cookie(request, response, name, "", 0)
                return response
            if reset.retry_after:
                return render(
                    status=429, error="Trop de tentatives de vérification. Réessaie plus tard.", retry_after=reset.retry_after,
                )
            return render(status=422, error="Le code est incorrect ou n’est plus actif.")

        result = service.confirm_registration(
            request_token, fields.get("code", ""), context=context, ip=ip,
            username=fields.get("username", ""), password=password,
            device=accounts.session_device(request.headers.get("user-agent", "")),
        )
        if result.session_token is not None:
            response = _after_auth(request, return_tag, dashboard=True)
            _sign_in(request, response, result.session_token)
            return response
        if result.retry_after:
            return render(status=429, error="Trop de tentatives de vérification. Réessaie plus tard.", retry_after=result.retry_after)
        if result.error == "username":
            return render(status=409, error="Ce pseudo est déjà utilisé.")
        if result.error == "unavailable":
            return render(status=409, error="Cette inscription n’a pas pu aboutir. Connecte-toi si tu as déjà un compte.")
        return render(status=422, error="Le code est incorrect ou n’est plus actif.")
    except EmailCodeRateLimited as error:
        return render(
            status=429, error="Attends avant de demander un autre code.", retry_after=error.retry_after,
            send_delay=error.retry_after,
        )
    except EmailCodeDeliveryError as error:
        if action == "resend":
            try:
                challenge = service.challenge(request_token, context=context)
            except (sqlite3.Error, OSError, ConfigurationError):
                return render(status=503, error=ACCOUNT_UNAVAILABLE)
        if error.retry_after is not None:
            return render(
                status=429, error="L’envoi est momentanément limité. Réessaie après le délai indiqué.",
                retry_after=error.retry_after, send_delay=error.retry_after,
            )
        return render(status=503, error="L’envoi du code a échoué. Réessaie dans un instant.")
    except (EmailVerificationError, accounts.AccountError) as error:
        return render(status=400, error=str(error))
    except (sqlite3.Error, OSError, ConfigurationError):
        return render(status=503, error=ACCOUNT_UNAVAILABLE)


def account_router(templates: Jinja2Templates) -> APIRouter:
    router = APIRouter()

    def login_form(request: Request, fields: dict[str, str]) -> Response:
        return_tag = _return_tag(fields.get("joueur", request.query_params.get("joueur", "")))
        destination = fields.get("retour", request.query_params.get("retour"))
        return_dashboard = destination == "profil"
        return_settings = destination == "parametres"
        from app.club_pages import club_tag
        try:
            club = club_tag(fields.get("club", request.query_params.get("club", "")))
        except ValueError:
            club = None
        days = fields.get("days", request.query_params.get("days", "7"))
        days = days if days in ("1", "7", "30", "today", "yesterday") else "7"

        def destination_for(account):
            if club and not (return_tag or return_dashboard or return_settings):
                return RedirectResponse(f"/clubs/{club[1:]}?days={days}", 303, headers=EMAIL_FORM_HEADERS)
            personal = bool(account and account.visible().primary_tag)
            return _after_auth(request, return_tag, dashboard=return_dashboard or personal, settings=return_settings)

        session = current_session(request)
        if session is not None:
            return destination_for(session.account)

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
                    retry_after = accounts.reserve_attempt(path, ip, username=username)
                    if retry_after:
                        status, error = 429, "Trop de tentatives. Réessaie dans quelques minutes."
                    else:
                        password = fields.get("password", "")
                        token = accounts.authenticate(
                            path, username, password, device=accounts.session_device(request.headers.get("user-agent", "")),
                        )
                        if token:
                            response = destination_for(accounts.read_account(path, token))
                            _sign_in(request, response, token)
                            return response
                        status, error = 401, "Pseudo ou mot de passe incorrect."
                except accounts.AccountError as invalid:
                    status, error = 400, str(invalid)
                except sqlite3.Error:
                    status, error = 503, ACCOUNT_UNAVAILABLE

        headers = dict(EMAIL_FORM_HEADERS)
        if retry_after:
            headers["Retry-After"] = str(retry_after)
        response = templates.TemplateResponse(
            request=request,
            name="account_form.html",
            context={
                "return_club": club, "club_days": days,
                "return_tag": return_tag, "return_dashboard": return_dashboard, "return_settings": return_settings,
                "csrf_token": csrf_token, "username": username[:32],
                "password_min": accounts.PASSWORD_MIN, "password_max": accounts.PASSWORD_MAX, "error": error,
                "password_reset_done": request.method == "GET" and request.query_params.get("mot-de-passe") == "reinitialise",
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
        return await asyncio.to_thread(login_form, request, fields)

    @router.api_route("/inscription", methods=["GET", "POST"], response_class=HTMLResponse)
    async def account_register(request: Request) -> Response:
        fields = await read_account_form(request, max_fields=7) if request.method == "POST" else {}
        return await asyncio.to_thread(_email_code_form, templates, request, fields, REGISTRATION)

    @router.api_route("/mot-de-passe-oublie", methods=["GET", "POST"], response_class=HTMLResponse)
    async def account_password_reset(request: Request) -> Response:
        fields = await read_account_form(request) if request.method == "POST" else {}
        return await asyncio.to_thread(_email_code_form, templates, request, fields, PASSWORD_RESET)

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
