"""Validate a website enquiry and shape the stored record.

This module does not talk to AWS. The Lambda handler and the local server
both call it, then decide where the record goes.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

SUCCESS_MESSAGE = "Thanks. We have your brief and will reply by email."
SAVE_FAILED_MESSAGE = "We could not save that brief. Please try again."
UNREADABLE_MESSAGE = "That brief could not be read."
TOO_LARGE_MESSAGE = "That brief is too large."

MAX_BODY_BYTES = 12_000
FIELDS = ("name", "email", "organisation", "phone", "interest", "message", "company_website")
INTERESTS = ("idea", "small-business", "enterprise")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class EnquiryRejected(Exception):
    """The visitor can correct this and try again."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def parse_body(raw: str, content_type: str) -> dict[str, str]:
    """Read a JSON object or a form body into the known fields."""
    if "application/json" in content_type.lower():
        return _parse_json(raw)
    return _parse_form(raw)


def accept_enquiry(fields: dict[str, str], now: datetime | None = None) -> dict[str, str] | None:
    """Return the item to store, or None when the honeypot caught a bot."""
    if fields.get("company_website", "").strip():
        return None

    name = _clean(fields.get("name", ""), 80)
    email = _clean(fields.get("email", ""), 254).lower()
    if not name or not email:
        raise EnquiryRejected("Enter your name and an email address.")
    if not EMAIL_RE.match(email):
        raise EnquiryRejected("Enter an email address we can reply to.")

    interest = _clean(fields.get("interest", ""), 40)
    if interest not in INTERESTS:
        raise EnquiryRejected("Choose the kind of work you need.")

    message = _clean_message(fields.get("message", ""), 2000)
    if not message:
        raise EnquiryRejected("Tell us what you want to build.")

    created = _utc(now)
    enquiry_id = uuid.uuid4().hex
    stamp = created.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    item = {
        "pk": "ENQUIRY",
        "sk": f"{stamp}#{enquiry_id}",
        "name": name,
        "email": email,
        "interest": interest,
        "message": message,
        "created_at": created.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    organisation = _clean(fields.get("organisation", ""), 120)
    if organisation:
        item["organisation"] = organisation

    phone = _clean(fields.get("phone", ""), 40)
    if phone:
        digits = re.sub(r"\D", "", phone)
        if not 8 <= len(digits) <= 15:
            raise EnquiryRejected("Enter a phone number we can call, or leave it blank.")
        item["phone"] = phone
        item["phone_digits"] = digits
    return item


def browser_page(message: str) -> str:
    """A tiny result page for a browser that posted the form without script."""
    safe = message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return (
        "<!DOCTYPE html><html lang=\"en-AU\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        "<title>Codified</title></head><body>"
        f"<p>{safe}</p><p><a href=\"/\">Back to Codified</a></p></body></html>"
    )


def _parse_json(raw: str) -> dict[str, str]:
    import json

    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError as error:
        raise EnquiryRejected(UNREADABLE_MESSAGE) from error
    if not isinstance(data, dict):
        raise EnquiryRejected(UNREADABLE_MESSAGE)
    return {key: _as_text(data.get(key, "")) for key in FIELDS}


def _parse_form(raw: str) -> dict[str, str]:
    from urllib.parse import parse_qs

    try:
        parsed = parse_qs(raw, keep_blank_values=True, strict_parsing=False, encoding="utf-8", errors="strict")
    except ValueError as error:
        raise EnquiryRejected(UNREADABLE_MESSAGE) from error
    return {key: (parsed.get(key) or [""])[0] for key in FIELDS}


def _as_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EnquiryRejected(UNREADABLE_MESSAGE)
    return str(value)


def _clean(value: str, limit: int) -> str:
    if any(ord(character) < 32 for character in value):
        raise EnquiryRejected(UNREADABLE_MESSAGE)
    text = " ".join(value.split())
    if len(text) > limit:
        raise EnquiryRejected("One of the fields is too long.")
    return text


def _clean_message(value: str, limit: int) -> str:
    if any(ord(character) < 32 and character not in "\n\r\t" for character in value):
        raise EnquiryRejected(UNREADABLE_MESSAGE)
    normalised = value.replace("\r\n", "\n").replace("\r", "\n")
    lines = [" ".join(line.split()) for line in normalised.split("\n")]
    text = "\n".join(line for line in lines if line).strip()
    if len(text) > limit:
        raise EnquiryRejected("The brief is too long.")
    return text


def _utc(now: datetime | None) -> datetime:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc)
