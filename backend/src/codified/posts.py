"""An article is a title, a piece of text, and one optional picture.

The public page reads these from DynamoDB. A picture is stored beside the
site, under media/posts/, which deploy leaves in place. The browser builds
the page from blocks, so the text is never inserted as HTML.
"""

from __future__ import annotations

import base64
import re
from datetime import datetime, timezone

try:
    from prose import document_blocks, opening_paragraph
except ImportError:
    from codified.prose import document_blocks, opening_paragraph

PARTITION = "POST"
SLUG_INDEX = "by-slug"
MEDIA_PREFIX = "media/posts"
MAX_TITLE = 140
MAX_BODY = 8_000
MAX_IMAGE_BYTES = 2_000_000
MAX_REQUEST_BYTES = 4_000_000
_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_IMAGE_KEY = re.compile(r"^media/posts/[a-z0-9]+(?:-[a-z0-9]+)*\.(?:jpg|png|webp)$")
_IMAGE_TYPES = {
    "image/jpeg": (".jpg", lambda data: data.startswith(b"\xff\xd8\xff")),
    "image/png": (".png", lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
    "image/webp": (".webp", lambda data: len(data) > 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"),
}


class PostRejected(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


def slug_for(title: str, message: str = "Give the article a title with letters or numbers.") -> str:
    pieces: list[str] = []
    current = ""
    for character in title.lower():
        if character.isalnum():
            current += character
        elif character in {"'", "’"}:
            continue
        elif current:
            pieces.append(current)
            current = ""
    if current:
        pieces.append(current)
    slug = "-".join(pieces)[:60].strip("-")
    if not _SLUG.match(slug):
        raise PostRejected(message)
    return slug


def accept_new(payload: object, now: datetime) -> dict:
    title, body, image = _fields(payload, image_required=False)
    created_at = _timestamp(now)
    slug = slug_for(title)
    return _record(slug, title, body, created_at, image)


def accept_update(payload: object) -> dict:
    if not isinstance(payload, dict) or "slug" not in payload:
        raise PostRejected("That article could not be read.")
    slug = _slug(payload.get("slug"))
    title, body, image = _fields(payload, image_required=False)
    supplied = isinstance(payload, dict) and "image" in payload
    return {
        "slug": slug,
        "title": title,
        "body": body,
        "image": image,
        "replace_image": supplied,
    }


def accept_delete(payload: object) -> str:
    if not isinstance(payload, dict):
        raise PostRejected("That article could not be read.")
    return _slug(payload.get("slug"))


def standfirst_text(body: str) -> str:
    text, _rest = opening_paragraph(body.splitlines())
    return text.replace("**", "")[:400]


def summary_view(item: dict[str, str]) -> dict[str, str]:
    return {
        "slug": item.get("slug", ""),
        "title": item.get("title", ""),
        "created_at": item.get("created_at", ""),
        "standfirst": standfirst_text(item.get("body", "")),
        "image": image_path(item.get("image", "")),
    }


def article_view(item: dict[str, str]) -> dict[str, object]:
    shown = summary_view(item)
    shown["body"] = item.get("body", "")
    shown["blocks"] = document_blocks(item.get("body", "").splitlines())
    return shown


def image_path(key: str) -> str:
    if _IMAGE_KEY.match(key or ""):
        return f"/{key}"
    return ""


def image_key(slug: str, extension: str) -> str:
    return f"{MEDIA_PREFIX}/{slug}{extension}"


def _record(slug: str, title: str, body: str, created_at: str, image: dict | None) -> dict:
    record = {
        "slug": slug,
        "title": title,
        "body": body,
        "created_at": created_at,
        "sk": f"{created_at}#{slug}",
    }
    if image is not None:
        record["image_bytes"] = image["data"]
        record["image_type"] = image["content_type"]
        record["image_ext"] = image["extension"]
    return record


def _fields(payload: object, image_required: bool) -> tuple[str, str, dict | None]:
    if not isinstance(payload, dict):
        raise PostRejected("That article could not be read.")
    title = _line(payload.get("title"), MAX_TITLE, "Give the article a title.")
    body = payload.get("body")
    if not isinstance(body, str):
        raise PostRejected("Write the article text.")
    body = body.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not body:
        raise PostRejected("Write the article text.")
    if len(body) > MAX_BODY:
        raise PostRejected("The article text is too long.")
    image = decode_image(payload.get("image")) if "image" in payload else None
    if image_required and image is None:
        raise PostRejected("Choose a picture.")
    return title, body, image


def decode_image(value: object) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise PostRejected("That picture could not be read.")
    content_type = str(value.get("content_type") or "").lower()
    kind = _IMAGE_TYPES.get(content_type)
    if kind is None:
        raise PostRejected("Use a JPEG, PNG, or WebP picture.")
    raw = value.get("data")
    if not isinstance(raw, str) or not raw:
        raise PostRejected("That picture could not be read.")
    try:
        data = base64.b64decode(raw, validate=True)
    except Exception as error:
        raise PostRejected("That picture could not be read.") from error
    if not data or len(data) > MAX_IMAGE_BYTES or not kind[1](data):
        raise PostRejected("Use a JPEG, PNG, or WebP picture under 2 MB.")
    return {"content_type": content_type, "data": data, "extension": kind[0]}


def _line(value: object, limit: int, message: str) -> str:
    if not isinstance(value, str):
        raise PostRejected(message)
    text = " ".join(value.split())
    if not text or len(text) > limit:
        raise PostRejected(message)
    return text


def _slug(value: object) -> str:
    if not isinstance(value, str) or not _SLUG.match(value):
        raise PostRejected("That article could not be read.")
    return value


def _timestamp(now: datetime) -> str:
    moment = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
