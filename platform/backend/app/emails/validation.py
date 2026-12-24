"""What an admin may type as the mail server and as the From address of the platform's emails."""

import ipaddress
import re
from email.message import EmailMessage
from email.utils import parseaddr, quote

from email_validator import EmailNotValidError, validate_email

MAX_SENDER = 254
MAX_HOST = 253
_HOST_CHARACTERS = re.compile(r"[A-Za-z0-9.:%_-]+")
_LABEL = re.compile(r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
_NEEDS_QUOTES = re.compile(r'[()<>@,:;".\[\]\\]')


def validate_host(value: str) -> str:
    """A host name (a single label such as `mailpit` too) or an IP address, or ValueError."""
    # The characters first: `ip_address` takes anything as an IPv6 scope, line breaks included.
    if len(value) <= MAX_HOST and _HOST_CHARACTERS.fullmatch(value):
        try:
            ipaddress.ip_address(value)
            return value
        except ValueError:
            if all(_LABEL.fullmatch(label) for label in value.split(".")):
                return value
    raise ValueError("The server must be a host name or an IP address, without scheme or port")


def validate_sender(value: str) -> str:
    """The sender normalised ("Name <address>"), or ValueError with a short reason."""
    value = value.strip()
    if not value or len(value) > MAX_SENDER:
        raise ValueError("The sender must be an address, at most 254 characters")
    if any(ch in value for ch in "\r\n\x00"):
        raise ValueError("The sender cannot contain line breaks")
    name, address = parseaddr(value)
    name = name.strip()
    if not address or "@" not in address:
        raise ValueError("The sender must contain an email address")
    try:
        # A home server may use a local domain (.lan, .home.arpa, .test): only the syntax counts.
        address = validate_email(
            address, check_deliverability=False, globally_deliverable=False, test_environment=True
        ).normalized
    except EmailNotValidError:
        raise ValueError("The sender's email address is not valid") from None
    if not name:
        return address
    # Not `formataddr`: it encodes a name with accents, and this is also what the form shows. The
    # email library encodes it when it writes the message.
    result = f'"{quote(name)}" <{address}>' if _NEEDS_QUOTES.search(name) else f"{name} <{address}>"
    if len(result) > MAX_SENDER:
        raise ValueError("The sender must be an address, at most 254 characters")
    check_header("From", result)
    return result


def check_header(name: str, value: str) -> None:
    """ValueError when `value` cannot travel in that header.

    The email library decodes `=?utf-8?…?=` in what it is given, line breaks included: found out
    here, and not when a sign-in code has to be sent.
    """
    message = EmailMessage()
    try:
        message[name] = value
        message.as_bytes()
    except Exception:  # its parser raises several types
        raise ValueError(f"This text cannot be used in the {name} header") from None
    if "=?" in value:
        raise ValueError(f"The {name} must be typed as it reads, not encoded")
