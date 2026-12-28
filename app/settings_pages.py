"""Page privée des paramètres du compte Brawliprout."""

import asyncio
import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from time import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.background import BackgroundTask

from app import account_pages, accounts
from app.account_deletion import LAST_ADMIN_MESSAGE, AccountDeletion, DeletedAccount
from app.account_security import EMAIL_NEW, EMAIL_OLD, AccountSecurity, SecurityError, SecurityUpdate, SessionExpired
from app.config import ConfigurationError
from app.email_verification import CODE_SECONDS, RESEND_SECONDS, EmailVerificationError
from app.presentation import PARIS

_HEADERS = {**account_pages.NO_STORE, "Referrer-Policy": "no-referrer"}
_MESSAGES = {
    "ancienne-adresse-confirmee": "L’adresse actuelle est confirmée.",
    "email-ajoute": "Ton adresse email a été vérifiée et enregistrée. Les autres sessions ont été fermées.",
    "email-modifie": "Ton adresse email a été modifiée. Les autres sessions ont été fermées.",
    "email-annule": "La demande de modification a été annulée.",
    "mot-de-passe-modifie": "Ton mot de passe a été modifié. Les autres sessions ont été fermées.",
    "appareil-deconnecte": "L’appareil a été déconnecté.",
    "autres-appareils-deconnectes": "Les autres appareils ont été déconnectés.",
    "suppression-annulee": "La demande de suppression a été annulée.",
}
_DEVICE_ACTIONS = {"revoke_device", "revoke_devices"}
_DELETION_ACTIONS = {"start_deletion", "send_deletion", "cancel_deletion", "confirm_deletion", "delete_legacy"}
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


def _notify_deleted(email: str) -> None:
    try:
        account_pages.ResendEmailSender().send_account_deleted(email)
    except Exception:
        logger.warning("Notification de suppression du compte indisponible.")


def _deletion_response(request: Request, deleted: DeletedAccount) -> RedirectResponse:
    response = RedirectResponse(request.url_for("home").path + "?compte=supprime", status_code=303, headers=_HEADERS)
    account_pages._clear_account_cookies(request, response)
    if deleted.email is not None:
        response.background = BackgroundTask(_notify_deleted, deleted.email)
    return response


def _deletion_action(
    request: Request, deletion: AccountDeletion, path: str, token: str, action: str, fields: dict[str, str], ip: str,
) -> RedirectResponse:
    csrf = fields.get("deletion_csrf", "")
    if action in {"start_deletion", "send_deletion"}:
        sender = account_pages.ResendEmailSender()
        if action == "start_deletion":
            delivery = deletion.start(token, fields.get("current_password", ""), ip=ip)
        else:
            delivery = deletion.resend(token, csrf, ip=ip)
        deletion.security.deliver(delivery, sender.send_account_deletion_code)
        return RedirectResponse(path + "?modifier=suppression#zone-de-danger", status_code=303, headers=_HEADERS)
    if action == "cancel_deletion":
        deletion.cancel(token, csrf)
        return RedirectResponse(path + "?etat=suppression-annulee#zone-de-danger", status_code=303, headers=_HEADERS)

    text = fields.get("confirmation", "")
    if action == "delete_legacy":
        deleted = deletion.confirm_legacy(token, fields.get("current_password", ""), text, ip=ip)
    else:
        deleted = deletion.confirm(token, csrf, fields.get("code", ""), text, ip=ip)
    return _deletion_response(request, deleted)


def _revoke_devices(path: Path, token: str, action: str, fields: dict[str, str]) -> SecurityUpdate:
    one_device = action == "revoke_device"
    if not one_device and fields.get("confirmation") != "1":
        raise SecurityError("Confirme la déconnexion des autres appareils.")
    count = accounts.revoke_devices(path, token, fields.get("session_id", "") if one_device else None)
    if count is None:
        raise SessionExpired()
    if one_device and not count:
        raise SecurityError("Cette session est introuvable ou déjà terminée.", 404)
    return SecurityUpdate("appareil-deconnecte" if one_device else "autres-appareils-deconnectes")


def _device_date(value: int | None) -> str:
    return datetime.fromtimestamp(value, PARIS).strftime("%d/%m/%Y à %H:%M") if value is not None else "Date inconnue"


def _settings_form(
    templates: Jinja2Templates, request: Request, session: account_pages.AccountSession, fields: dict[str, str],
) -> Response:
    service = AccountSecurity(account_pages._archive_path(request), clock=time)
    deletion = AccountDeletion(service.path, clock=time)
    path = request.url_for("account_settings").path
    section = request.query_params.get("modifier")
    error, status, retry_after = None, 200, 0
    action = fields.get("action", "")
    if request.method == "POST":
        section = "mot-de-passe" if action == "password" else "email"
        if action in _DEVICE_ACTIONS:
            section = "appareils" if action == "revoke_devices" else None
        elif action in _DELETION_ACTIONS:
            section = "suppression"
        ip = request.client.host if request.client is not None else ""
        change_csrf = fields.get("change_csrf", "")
        try:
            account_pages.require_csrf(fields, session.csrf_token)
            if action in _DEVICE_ACTIONS:
                result = _revoke_devices(service.path, session.token, action, fields)
            elif action in _DELETION_ACTIONS:
                return _deletion_action(request, deletion, path, session.token, action, fields, ip)
            elif action == "password":
                password = fields.get("password", "")
                if password != fields.get("password_confirmation", ""):
                    raise SecurityError("Les mots de passe doivent être identiques.")
                result = service.change_password(
                    session.token, fields.get("current_password", ""), password, ip=ip,
                    device=accounts.session_device(request.headers.get("user-agent", "")),
                )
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
                result = service.confirm_email(
                    session.token, change_csrf, fields.get("code", ""), ip=ip,
                    device=accounts.session_device(request.headers.get("user-agent", "")),
                )
            elif action == "cancel_email":
                service.cancel_email(session.token, change_csrf)
                result = SecurityUpdate("email-annule")
            else:
                raise SecurityError("Action de compte inconnue.")
            anchor = "#appareils-connectes" if action in _DEVICE_ACTIONS else ""
            response = RedirectResponse(path + "?etat=" + result.notice + anchor, status_code=303, headers=_HEADERS)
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
        devices = accounts.connected_devices(service.path, session.token)
        deletion_state = deletion.state(session.token) if section == "suppression" else None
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
    deletion_request = deletion_state.pending if deletion_state else None
    active_code = change and change.state == "sent"
    if deletion_state is not None:
        code_expiry, resend_at = 0, 0
        active_code = deletion_request and deletion_request.code_state == "sent"
        if deletion_request and deletion_request.code_expires_at is not None:
            code_expiry = min(deletion_request.expires_at, deletion_request.code_expires_at)
            resend_at = deletion_request.code_expires_at - CODE_SECONDS + RESEND_SECONDS
        if retry_after and action == "send_deletion":
            resend_at = max(resend_at, now + retry_after)
    notice = request.query_params.get("etat") if request.method == "GET" else None
    success = _MESSAGES.get(notice)
    device_notice = notice in {"appareil-deconnecte", "autres-appareils-deconnectes"}
    deletion_notice = notice == "suppression-annulee"
    return templates.TemplateResponse(
        request=request, name="account_settings.html", status_code=status,
        headers={**_HEADERS, **({"Retry-After": str(retry_after)} if retry_after else {})},
        context={
            "account": session.account.visible(), "form_path": path, "edit": section, "error": error,
            "success": success if not (device_notice or deletion_notice) else None,
            "device_success": success if device_notice else None,
            "deletion_success": success if deletion_notice else None,
            "csrf_token": session.csrf_token, "change_csrf": settings.change_csrf,
            "account_email": _masked(settings.email), "changing_email": change is not None,
            "old_step": change is not None and change.purpose == EMAIL_OLD,
            "new_step": change is not None and change.purpose == EMAIL_NEW,
            "new_email": _masked(change.new_email) if change else None,
            "code_requested": bool(code_expiry), "code_available": bool(active_code and code_expiry > now),
            "server_now": now, "expires_at": code_expiry, "resend_at": resend_at,
            "password_min": accounts.PASSWORD_MIN, "password_max": accounts.PASSWORD_MAX,
            "devices": devices, "other_devices": any(not device.is_current for device in devices), "device_date": _device_date,
            "deletion_pending": deletion_request is not None,
            "deletion_csrf": deletion_state.csrf_token if deletion_state else "",
            "deletion_blocked": bool(deletion_state and deletion_state.blocked),
            "last_admin_message": LAST_ADMIN_MESSAGE,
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
