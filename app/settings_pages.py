"""Page privée des paramètres du compte Brawliprout."""

import asyncio
import logging
import sqlite3
from time import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.background import BackgroundTask

from app import account_pages, accounts
from app.account_security import EMAIL_NEW, EMAIL_OLD, AccountSecurity, SecurityError, SecurityUpdate, SessionExpired
from app.config import ConfigurationError
from app.email_verification import CODE_SECONDS, RESEND_SECONDS, EmailVerificationError

_HEADERS = {**account_pages.NO_STORE, "Referrer-Policy": "no-referrer"}
_MESSAGES = {
    "ancienne-adresse-confirmee": "L’adresse actuelle est confirmée.",
    "email-ajoute": "Ton adresse email a été vérifiée et enregistrée.",
    "email-modifie": "Ton adresse email a été modifiée. Les autres sessions ont été fermées.",
    "email-annule": "La demande de modification a été annulée.",
    "mot-de-passe-modifie": "Ton mot de passe a été modifié. Les autres sessions ont été fermées.",
}
logger = logging.getLogger(__name__)


def _login(request: Request) -> RedirectResponse:
    return RedirectResponse(
        request.url_for("account_login").path + "?retour=parametres", status_code=303, headers=_HEADERS,
    )


def _masked(email: str | None) -> str | None:
    if email is None:
        return None
    local, _, domain = email.rpartition("@")
    return f"{local[:1]}••••@{domain}"


def _notify(result: SecurityUpdate) -> None:
    try:
        sender = account_pages.ResendEmailSender()
    except ConfigurationError:
        logger.warning("Notification de sécurité du compte indisponible.")
        return
    for recipient in result.recipients:
        try:
            if result.notice == "email-modifie":
                sender.send_email_changed(recipient)
            else:
                sender.send_password_changed(recipient, keep_current_session=True)
        except Exception:
            logger.warning("Échec d’une notification de sécurité du compte.")


def _settings_form(
    templates: Jinja2Templates, request: Request, session: account_pages.AccountSession, fields: dict[str, str],
) -> Response:
    service = AccountSecurity(account_pages._archive_path(request), clock=time)
    path = request.url_for("account_settings").path
    section = request.query_params.get("modifier")
    error, status, retry_after = None, 200, 0
    action = fields.get("action", "")
    if request.method == "POST":
        section = "mot-de-passe" if action == "password" else "email"
        ip = request.client.host if request.client is not None else ""
        change_csrf = fields.get("change_csrf", "")
        try:
            account_pages.require_csrf(fields, session.csrf_token)
            if action == "password":
                password = fields.get("password", "")
                if password != fields.get("password_confirmation", ""):
                    raise SecurityError("Les mots de passe doivent être identiques.")
                result = service.change_password(session.token, fields.get("current_password", ""), password, ip=ip)
            elif action in {"start_email", "send_email"}:
                sender = account_pages.ResendEmailSender()
                if action == "start_email":
                    delivery = service.start_email(
                        session.token, fields.get("email", ""), fields.get("current_password", ""), ip=ip,
                    )
                else:
                    delivery = service.send_again(session.token, change_csrf, ip=ip)
                service.deliver(
                    delivery, lambda email, code: sender.send_account_email_code(email, code, previous=delivery.purpose == EMAIL_OLD),
                )
                return RedirectResponse(path, status_code=303, headers=_HEADERS)
            elif action == "confirm_email":
                result = service.confirm_email(session.token, change_csrf, fields.get("code", ""), ip=ip)
            elif action == "cancel_email":
                service.cancel_email(session.token, change_csrf)
                result = SecurityUpdate("email-annule")
            else:
                raise SecurityError("Action de compte inconnue.")
            response = RedirectResponse(path + "?etat=" + result.notice, status_code=303, headers=_HEADERS)
            if result.session_token is not None:
                account_pages._sign_in(request, response, result.session_token)
            if result.recipients:
                response.background = BackgroundTask(_notify, result)
            return response
        except SessionExpired:
            return _login(request)
        except SecurityError as failure:
            error, status, retry_after = str(failure), failure.status, failure.retry_after
        except HTTPException as failure:
            error, status = failure.detail, failure.status_code
        except (accounts.AccountError, EmailVerificationError) as failure:
            error, status = str(failure), 400
        except ConfigurationError:
            error, status = "La vérification par email est momentanément indisponible.", 503
        except (sqlite3.Error, OSError):
            error, status = account_pages.ACCOUNT_UNAVAILABLE, 503

    try:
        settings = service.settings(session.token)
    except SessionExpired:
        return _login(request)
    except (sqlite3.Error, OSError):
        return HTMLResponse(account_pages.ACCOUNT_UNAVAILABLE, status_code=503, headers=_HEADERS)

    now = int(time())
    code_expiry, resend_at = 0, 0
    change = settings.change
    if change and change.code_expires_at is not None:
        code_expiry = min(change.expires_at, change.code_expires_at)
        resend_at = change.code_expires_at - CODE_SECONDS + RESEND_SECONDS
    if retry_after and action == "send_email":
        resend_at = max(resend_at, now + retry_after)
    return templates.TemplateResponse(
        request=request, name="account_settings.html", status_code=status,
        headers={**_HEADERS, **({"Retry-After": str(retry_after)} if retry_after else {})},
        context={
            "account": session.account, "form_path": path, "edit": section, "error": error,
            "success": _MESSAGES.get(request.query_params.get("etat")) if request.method == "GET" else None,
            "csrf_token": session.csrf_token, "change_csrf": settings.change_csrf,
            "account_email": _masked(settings.email), "changing_email": change is not None,
            "old_step": change is not None and change.purpose == EMAIL_OLD,
            "new_step": change is not None and change.purpose == EMAIL_NEW,
            "new_email": _masked(change.new_email) if change else None,
            "code_requested": bool(code_expiry), "code_available": bool(change and change.state == "sent" and code_expiry > now),
            "server_now": now, "expires_at": code_expiry, "resend_at": resend_at,
            "password_min": accounts.PASSWORD_MIN, "password_max": accounts.PASSWORD_MAX,
        },
    )


def settings_router(templates: Jinja2Templates) -> APIRouter:
    router = APIRouter()

    @router.api_route("/parametres", methods=["GET", "POST"], response_class=HTMLResponse)
    async def account_settings(request: Request) -> Response:
        session = await asyncio.to_thread(account_pages.current_session, request)
        if session is None:
            return _login(request)
        fields = await account_pages.read_account_form(request) if request.method == "POST" else {}
        return await asyncio.to_thread(_settings_form, templates, request, session, fields)

    return router
