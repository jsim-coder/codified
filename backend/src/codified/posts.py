"""An article is a title, a piece of text, and up to eight pictures.

The public page reads these from DynamoDB. Pictures are stored beside the
site, under media/posts/, which deploy leaves in place. The first picture is
the icon and the image at the top of the article. The rest sit under the text.
The browser builds the page from blocks, so the text is never inserted as HTML.
"""

from __future__ import annotations

import base64
import json
import re
import uuid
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
MAX_PICTURES = 8
_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_IMAGE_KEY = re.compile(r"^media/posts/[a-z0-9]+(?:-[a-z0-9]+)*\.(?:jpg|png|webp)$")
_NESTED_KEY = re.compile(r"^media/posts/[a-z0-9]+(?:-[a-z0-9]+)*/[0-9]{2}\.(?:jpg|png|webp)$")
_INCOMING = re.compile(r"^media/incoming/[0-9a-f]{32}\.(?:jpg|png|webp)$")
UPLOAD_SECONDS = 60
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
    paths = picture_paths(item)
    return {
        "slug": item.get("slug", ""),
        "title": item.get("title", ""),
        "created_at": item.get("created_at", ""),
        "standfirst": standfirst_text(item.get("body", "")),
        "image": paths[0] if paths else "",
    }


def article_view(item: dict[str, str]) -> dict[str, object]:
    shown = summary_view(item)
    shown["body"] = item.get("body", "")
    shown["blocks"] = document_blocks(item.get("body", "").splitlines())
    shown["images"] = picture_paths(item)
    return shown


def image_path(key: str) -> str:
    if _IMAGE_KEY.match(key or "") or _NESTED_KEY.match(key or ""):
        return f"/{key}"
    return ""


def picture_paths(item: dict) -> list[str]:
    """Public paths, icon first. A stored list wins. An older single key still works."""
    keys = stored_picture_keys(str(item.get("images") or ""))
    if not keys:
        legacy = str(item.get("image") or "")
        if image_path(legacy):
            keys = [legacy]
    return [f"/{key}" for key in keys]


def stored_picture_keys(value: str) -> list[str]:
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [key for key in parsed if isinstance(key, str) and image_path(key)]


def is_incoming_picture(key: str) -> bool:
    return bool(_INCOMING.match(key))


def picture_request(payload: dict) -> list[str] | None:
    """The ordered picture keys, when the caller sent image_keys. None means leave them."""
    if "image_keys" not in payload:
        return None
    raw = payload.get("image_keys")
    if not isinstance(raw, list) or len(raw) > MAX_PICTURES:
        raise PostRejected("Use up to 8 pictures.")
    keys: list[str] = []
    for key in raw:
        if not isinstance(key, str) or not key:
            raise PostRejected("That picture could not be read.")
        keys.append(key)
    return keys


def owns_picture(slug: str, key: str) -> bool:
    """True when the key is already stored for this article."""
    if _NESTED_KEY.match(key):
        return key.split("/")[2] == slug
    if _IMAGE_KEY.match(key):
        return key.split("/")[2].startswith(slug + ".")
    return False


def fresh_picture_key(slug: str, extension: str, taken: set[str]) -> str:
    for number in range(1, MAX_PICTURES + 1):
        key = f"{MEDIA_PREFIX}/{slug}/{number:02d}{extension}"
        if key not in taken:
            return key
    raise PostRejected("Use up to 8 pictures.")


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


def accept_upload(payload: object) -> dict[str, str]:
    """Name a picture the admin will upload directly, before the article or project is saved."""
    if not isinstance(payload, dict):
        raise PostRejected("That picture could not be read.")
    if payload.get("purpose") not in {"post", "project"}:
        raise PostRejected("Choose an article or a project picture.")
    content_type = str(payload.get("content_type") or "").lower()
    kind = _IMAGE_TYPES.get(content_type)
    if kind is None:
        raise PostRejected("Use a JPEG, PNG, or WebP picture.")
    return {"key": f"media/incoming/{uuid.uuid4().hex}{kind[0]}", "content_type": content_type}


def claim_incoming(key: str, data: bytes) -> dict:
    """Check a picture that was uploaded to the incoming prefix."""
    if not _INCOMING.match(key):
        raise PostRejected("That picture could not be read.")
    extension = key[key.rfind(".") :]
    matched = next((item for item in _IMAGE_TYPES.items() if item[1][0] == extension), None)
    if matched is None or not data or len(data) > MAX_IMAGE_BYTES or not matched[1][1](data):
        raise PostRejected("Use a JPEG, PNG, or WebP picture under 2 MB.")
    return {"content_type": matched[0], "data": data, "extension": extension, "incoming_key": key}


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
