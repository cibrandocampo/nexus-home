"""The From address of the platform's emails: "Name <address>" or a bare address."""

from email.utils import formataddr, parseaddr

from email_validator import EmailNotValidError, validate_email

MAX_SENDER = 254


def validate_sender(value: str) -> str:
    """The sender normalised ("Name <address>"), or ValueError with a short reason."""
    value = value.strip()
    if not value or len(value) > MAX_SENDER:
        raise ValueError("The sender must be an address, at most 254 characters")
    if any(ch in value for ch in "\r\n\x00"):
        raise ValueError("The sender cannot contain line breaks")
    name, address = parseaddr(value)
    if not address or "@" not in address:
        raise ValueError("The sender must contain an email address")
    try:
        # A home server may use a local domain (.lan, .home.arpa, .test): only the syntax counts.
        address = validate_email(
            address, check_deliverability=False, globally_deliverable=False, test_environment=True
        ).normalized
    except EmailNotValidError:
        raise ValueError("The sender's email address is not valid") from None
    return formataddr((name, address)) if name else address
