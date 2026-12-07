"""Validate a website enquiry and shape the stored record.

This module does not talk to AWS. The Lambda handler and the local server
both call it, then decide where the record goes.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

SUCCESS_MESSAGE = "Thanks. We have your brief and will reply by email."
SAVE_FAILED_MESSAGE = "We could not save that brief. Please try again."
UNREADABLE_MESSAGE = "That brief could not be read."
TOO_LARGE_MESSAGE = "That brief is too large."

SYDNEY = ZoneInfo("Australia/Sydney")

MAX_BODY_BYTES = 12_000
MAX_COMMENT_CHARS = 500
MAX_COMMENTS = 20
FIELDS = ("name", "email", "organisation", "phone", "interest", "message", "company_website")
INTERESTS = ("idea", "small-business", "enterprise")
INTEREST_LABELS = {
    "idea": "Creator",
    "small-business": "Small business",
    "enterprise": "Enterprise",
}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ENQUIRY_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z#[0-9a-f]{32}$")
STATUSES = ("open", "complete")
COMPLETE_NOTE = "Marked complete."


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
    item["status"] = "open"
    item["comments"] = "[]"
    return item


def describe_enquiry(enquiry: dict[str, str]) -> dict[str, object]:
    """Fields the admin list may show. Times are in Sydney."""
    created = datetime.strptime(enquiry["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    local = created.astimezone(SYDNEY)
    status = enquiry.get("status") or "open"
    if status not in STATUSES:
        status = "open"
    return {
        "id": enquiry.get("sk", ""),
        "received": local.strftime("%d %b %Y %H:%M %Z"),
        "name": enquiry.get("name", ""),
        "email": enquiry.get("email", ""),
        "organisation": enquiry.get("organisation", ""),
        "phone": enquiry.get("phone", ""),
        "interest": INTEREST_LABELS.get(enquiry.get("interest", ""), enquiry.get("interest", "")),
        "message": enquiry.get("message", ""),
        "status": status,
        "comments": [
            {"at": _sydney_text(entry["at"]), "text": entry["text"]}
            for entry in _stored_comments(enquiry.get("comments", ""))
        ],
    }


def enquiry_cursor(value: object) -> str:
    """The admin list continues after this brief id. Blank starts at the newest."""
    if value is None or value == "":
        return ""
    if not isinstance(value, str) or not ENQUIRY_ID_RE.match(value):
        raise EnquiryRejected("That page of briefs could not be read.")
    return value


def accept_update(raw: str) -> dict[str, str]:
    """Validate an admin note or status change. Does not read the stored brief."""
    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError as error:
        raise EnquiryRejected(UNREADABLE_MESSAGE) from error
    if not isinstance(data, dict):
        raise EnquiryRejected(UNREADABLE_MESSAGE)

    enquiry_id = data.get("id", "")
    if not isinstance(enquiry_id, str) or not ENQUIRY_ID_RE.match(enquiry_id):
        raise EnquiryRejected("That brief was not found.")

    change = {"id": enquiry_id}
    if "status" in data and data.get("status") not in ("", None):
        status = data.get("status")
        if not isinstance(status, str) or status not in STATUSES:
            raise EnquiryRejected("That brief could not be updated.")
        change["status"] = status
    if "comment" in data and data.get("comment") not in ("", None):
        comment = data.get("comment")
        if not isinstance(comment, str):
            raise EnquiryRejected(UNREADABLE_MESSAGE)
        change["comment"] = _clean(comment, MAX_COMMENT_CHARS, "Enter a shorter note.")
        if not change["comment"]:
            del change["comment"]
    if "status" not in change and "comment" not in change:
        raise EnquiryRejected("Choose a status or enter a note.")
    return change


def next_enquiry_state(item: dict[str, str], change: dict[str, str], now: datetime | None = None) -> dict[str, str]:
    """Return the status and comment list to store on an existing brief."""
    comments = _stored_comments(item.get("comments", ""))
    if "comment" in change:
        if len(comments) >= MAX_COMMENTS:
            raise EnquiryRejected("That brief already has 20 notes.")
        comments.append({"at": _utc(now).strftime("%Y-%m-%dT%H:%M:%SZ"), "text": change["comment"]})
    previous = item.get("status") or "open"
    status = change.get("status", previous)
    if status not in STATUSES:
        raise EnquiryRejected("That brief could not be updated.")
    if status == "complete" and previous != "complete":
        comments.append({"at": _utc(now).strftime("%Y-%m-%dT%H:%M:%SZ"), "text": COMPLETE_NOTE})
    return {"status": status, "comments": json.dumps(comments, ensure_ascii=True)}


def alert_text(enquiry: dict[str, str]) -> str:
    """Plain-text admin alert. Times are shown in Sydney."""
    created = datetime.strptime(enquiry["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    local = created.astimezone(SYDNEY)
    lines = [
        "New website brief.",
        "",
        f"Name: {enquiry['name']}",
        f"Email: {enquiry['email']}",
    ]
    if enquiry.get("organisation"):
        lines.append(f"Organisation: {enquiry['organisation']}")
    if enquiry.get("phone"):
        lines.append(f"Phone: {enquiry['phone']}")
    lines.append(f"Work: {INTEREST_LABELS.get(enquiry.get('interest', ''), enquiry.get('interest', ''))}")
    lines.extend(["", enquiry.get("message", ""), "", f"Received: {local.strftime('%d %b %Y %H:%M %Z')}"])
    return "\n".join(lines)


def _acknowledgement_parts() -> tuple[str, str]:
    """Subject and body from acknowledgement.txt, which sits beside this module."""
    raw = Path(__file__).with_name("acknowledgement.txt").read_text(encoding="utf-8")
    lines = [line for line in raw.splitlines() if not line.startswith("#")]
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines or not lines[0].strip():
        raise ValueError("The acknowledgement template needs a subject.")
    subject = lines[0].strip()
    body_lines = lines[1:]
    if body_lines and not body_lines[0].strip():
        body_lines = body_lines[1:]
    body = "\n".join(body_lines).strip()
    if not body:
        raise ValueError("The acknowledgement template needs a message.")
    return subject, body + "\n"


_ACK_SUBJECT, _ACK_BODY = _acknowledgement_parts()


def acknowledgement_subject(enquiry: dict[str, str]) -> str:
    """Subject line for the reply to the person who left the brief."""
    return _ACK_SUBJECT.replace("{name}", enquiry["name"])


def acknowledgement_text(enquiry: dict[str, str]) -> str:
    """Plain-text reply to the person who left the brief."""
    return _ACK_BODY.replace("{name}", enquiry["name"])


def visitor_address(enquiry: dict[str, str]) -> str:
    """The address that receives the acknowledgement."""
    return enquiry["email"]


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


def _clean(value: str, limit: int, too_long: str = "One of the fields is too long.") -> str:
    if any(ord(character) < 32 for character in value):
        raise EnquiryRejected(UNREADABLE_MESSAGE)
    text = " ".join(value.split())
    if len(text) > limit:
        raise EnquiryRejected(too_long)
    return text


def _stored_comments(raw: str) -> list[dict[str, str]]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    comments = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        text = entry.get("text")
        stamp = entry.get("at")
        if isinstance(text, str) and text and isinstance(stamp, str) and stamp:
            comments.append({"at": stamp, "text": text})
    return comments


def _sydney_text(stamp: str) -> str:
    try:
        created = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return stamp
    return created.astimezone(SYDNEY).strftime("%d %b %Y %H:%M %Z")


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
