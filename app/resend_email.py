"""Adaptateur Resend pour les emails de vérification et commande de test."""

import argparse
import os
import re
import secrets
from email.headerregistry import Address

import httpx
from email_validator import validate_email
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from app.brand import site_brand
from app.config import ROOT_DIR, ConfigurationError
from app.email_verification import EmailCodeDeliveryError, EmailVerificationError, RESEND_SECONDS, normalize_email

RESEND_URL = "https://api.resend.com/emails"
RESEND_TIMEOUT = httpx.Timeout(8.0, connect=3.0)
SUBJECT = f"Ton code de vérification {site_brand.name}"
PASSWORD_RESET_SUBJECT = f"Réinitialise ton mot de passe {site_brand.name}"
PASSWORD_CHANGED_SUBJECT = f"Ton mot de passe {site_brand.name} a été modifié"
VERIFY_ADDRESS_SUBJECT = f"Vérifie ta nouvelle adresse email {site_brand.name}"
CONFIRM_ADDRESS_CHANGE_SUBJECT = f"Confirme le changement de ton adresse email {site_brand.name}"
ADDRESS_CHANGED_SUBJECT = f"Ton adresse email {site_brand.name} a été modifiée"
DELETION_CODE_SUBJECT = f"Confirme la suppression de ton compte {site_brand.name}"
ACCOUNT_DELETED_SUBJECT = f"Ton compte {site_brand.name} a été supprimé"
TEST_CODE = "000123"
TEMPLATES = Environment(
    loader=FileSystemLoader(ROOT_DIR / "app" / "templates" / "email"),
    autoescape=select_autoescape(("html",)),
    undefined=StrictUndefined,
)


class ResendDeliveryError(EmailCodeDeliveryError):
    def __init__(self, message: str, *, status_code: int | None = None, retry_after: int | None = None):
        super().__init__(message, retry_after=retry_after)
        self.status_code = status_code


class _TestCommandParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.exit(2, "Utilise --to ADRESSE --send pour envoyer un email de test.\n")


def _sender_address() -> str:
    value = os.environ.get("BRAWL_EMAIL_FROM", "")
    if "\r" not in value and "\n" not in value:
        try:
            sender = validate_email(
                value.strip(), allow_display_name=True, allow_smtputf8=False, check_deliverability=False,
            )
            name = sender.display_name
            if not name or name.casefold() == "brawliprout":
                name = site_brand.name
            return str(Address(display_name=name, addr_spec=sender.ascii_email))
        except ValueError:
            pass
    raise ConfigurationError("Renseigne une adresse d’expédition valide dans BRAWL_EMAIL_FROM.")


def _http_error(response: httpx.Response) -> ResendDeliveryError:
    status = response.status_code
    if status == 429:
        retry = response.headers.get("retry-after") or response.headers.get("ratelimit-reset", "")
        delay = int(retry) if re.fullmatch(r"[0-9]{1,9}", retry) else RESEND_SECONDS
        return ResendDeliveryError(
            f"Resend limite les envois. Réessaie dans {delay} s.", status_code=status, retry_after=delay,
        )
    if status in {401, 403}:
        message = "Resend a refusé la clé d’envoi ou ses permissions."
    elif status == 422:
        message = "Resend a refusé les paramètres du message."
    elif response.is_server_error:
        message = "Resend est momentanément indisponible."
    else:
        message = "Resend a refusé l’envoi."
    return ResendDeliveryError(message, status_code=status)


def _check_receipt(response: httpx.Response) -> None:
    try:
        receipt = response.json()
    except ValueError:
        receipt = None
    message_id = receipt.get("id") if isinstance(receipt, dict) else None
    if not isinstance(message_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", message_id):
        raise ResendDeliveryError("Resend a renvoyé une réponse d’envoi invalide.", status_code=response.status_code)


def _validate_code(code: str) -> None:
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
        raise EmailVerificationError("Le code doit contenir six chiffres.")


class ResendEmailSender:
    """Implémente EmailCodeSender avec un seul destinataire par appel."""

    def __init__(self, *, transport: httpx.BaseTransport | None = None):
        if os.environ.get("BRAWL_EMAIL_PROVIDER", "").strip() != "resend":
            raise ConfigurationError("L’envoi est indisponible. Renseigne BRAWL_EMAIL_PROVIDER=resend.")
        api_key = os.environ.get("RESEND_API_KEY", "").strip()
        if not re.fullmatch(r"re_[a-zA-Z0-9_-]{8,256}", api_key):
            raise ConfigurationError("Renseigne une clé d’envoi valide dans RESEND_API_KEY.")
        if api_key == os.environ.get("BRAWL_EMAIL_CODE_SECRET", "").strip():
            raise ConfigurationError("Utilise deux clés distinctes pour Resend et les codes de vérification.")
        self._api_key = api_key
        self._sender = _sender_address()
        self._transport = transport

    def send_code(self, email: str, code: str) -> None:
        self._send(email, code, test=False)

    def send_password_reset_code(self, email: str, code: str) -> None:
        self._send(email, code, test=False, reset=True)

    def send_password_changed(self, email: str, *, keep_current_session: bool = False) -> None:
        self._send_message(email, PASSWORD_CHANGED_SUBJECT, code=None, keep_current_session=keep_current_session)

    def send_account_email_code(self, email: str, code: str, *, previous: bool) -> None:
        _validate_code(code)
        subject = CONFIRM_ADDRESS_CHANGE_SUBJECT if previous else VERIFY_ADDRESS_SUBJECT
        self._send_message(email, subject, code=code, email_action="old" if previous else "new")

    def send_email_changed(self, email: str) -> None:
        self._send_message(email, ADDRESS_CHANGED_SUBJECT, code=None, email_action="changed")

    def send_account_deletion_code(self, email: str, code: str) -> None:
        _validate_code(code)
        self._send_message(email, DELETION_CODE_SUBJECT, code=code, email_action="delete")

    def send_account_deleted(self, email: str) -> None:
        self._send_message(email, ACCOUNT_DELETED_SUBJECT, code=None, email_action="deleted")

    def _send(self, email: str, code: str, *, test: bool, reset: bool = False) -> None:
        _validate_code(code)
        subject = PASSWORD_RESET_SUBJECT if reset else SUBJECT
        self._send_message(email, f"[Test] {subject}" if test else subject, code=code, reset=reset, test=test)

    def _send_message(
        self, email: str, subject: str, *, code: str | None, reset: bool = False, test: bool = False,
        email_action: str = "", keep_current_session: bool = False,
    ) -> None:
        recipient = normalize_email(email)
        context = {
            "subject": subject, "code": code, "reset": reset, "test": test,
            "email_action": email_action, "keep_current_session": keep_current_session,
        }
        payload = {
            "from": self._sender,
            "to": [recipient],
            "subject": subject,
            "html": TEMPLATES.get_template("verification.html").render(site_brand=site_brand, **context),
            "text": TEMPLATES.get_template("verification.txt").render(site_brand=site_brand, **context),
        }
        self._deliver(payload, f"verification/{secrets.token_urlsafe(32)}")

    def send_inactivity_notice(self, email: str, notice_key: str) -> None:
        self._deliver({
            "from": self._sender,
            "to": [normalize_email(email)],
            "subject": "BSTracker · Ton compte est inactif",
            "text": ("Ton compte BSTracker arrive au terme de sa période d’inactivité. "
                     "Sans reconnexion, il pourra être supprimé au plus tôt dans 30 jours. "
                     "Pour le garder, connecte-toi sur " + site_brand.url + "/connexion. "
                     "Une collecte automatique de jeu ne suffit pas. Les archives de jeu partagées "
                     "ont une durée distincte. Pour obtenir une copie ou demander de l’aide, écris à "
                     "contact@bstracker.fr. Ne communique jamais ton code ou ton mot de passe."),
        }, "inactivity/" + notice_key)

    def _deliver(self, payload: dict, key: str) -> None:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Idempotency-Key": key,
        }
        # Une relance réseau ou 5xx réutilise le message et sa clé, même si
        # Resend a déjà accepté la première requête.
        with httpx.Client(
            verify=True, timeout=RESEND_TIMEOUT, follow_redirects=False, trust_env=False, transport=self._transport,
        ) as client:
            for _ in range(2):
                try:
                    response = client.post(RESEND_URL, headers=headers, json=payload)
                except httpx.RequestError:
                    error = ResendDeliveryError("Impossible de joindre Resend.")
                    continue
                if response.is_success:
                    _check_receipt(response)
                    return
                error = _http_error(response)
                if not response.is_server_error:
                    break
        raise error


def main(argv: list[str] | None = None) -> int:
    parser = _TestCommandParser(description=f"Envoie un email de test {site_brand.name} avec un code fictif.")
    parser.add_argument("--to", required=True, metavar="ADRESSE", help="Destinataire unique du test.")
    parser.add_argument("--send", required=True, action="store_true", help="Confirme l’envoi réel du message de test.")
    args = parser.parse_args(argv)
    try:
        ResendEmailSender()._send(args.to, TEST_CODE, test=True)
    except (ConfigurationError, EmailVerificationError) as error:
        parser.exit(1, f"{error}\n")
    print("Email de test accepté par Resend.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
