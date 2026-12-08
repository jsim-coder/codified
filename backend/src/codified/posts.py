"""An article is a title, a piece of text, and up to eight pictures.

The public page reads these from DynamoDB. Pictures are stored beside the
site, under media/posts/, which deploy leaves in place. One picture can be the
icon and one can be the heading. A hidden picture stays stored and is left off
the public page. The rest of the visible pictures sit under the text. The
browser builds the page from blocks, so the text is never inserted as HTML.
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
MAX_IMAGE_BYTES = 5_000_000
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


def is_hidden(item: dict) -> bool:
    return str(item.get("hidden") or "").lower() == "true"


def summary_view(item: dict[str, str]) -> dict[str, str]:
    icon, _paths, _heading = _public_picture_paths(item)
    return {
        "slug": item.get("slug", ""),
        "title": item.get("title", ""),
        "created_at": item.get("created_at", ""),
        "standfirst": standfirst_text(item.get("body", "")),
        "image": icon,
        "hidden": "true" if is_hidden(item) else "false",
    }


def article_view(item: dict[str, str]) -> dict[str, object]:
    shown = summary_view(item)
    _icon, paths, heading = _public_picture_paths(item)
    shown["body"] = item.get("body", "")
    shown["blocks"] = document_blocks(item.get("body", "").splitlines())
    shown["heading"] = heading
    shown["images"] = paths
    return shown


def admin_view(item: dict[str, str]) -> dict[str, object]:
    shown = summary_view(item)
    shown["body"] = item.get("body", "")
    shown["pictures"] = [
        {
            "key": picture["key"],
            "src": f"/{picture['key']}",
            "icon": picture["icon"],
            "heading": picture["heading"],
            "hidden": picture["hidden"],
        }
        for picture in stored_pictures(item)
    ]
    return shown


def image_path(key: str) -> str:
    if _IMAGE_KEY.match(key or "") or _NESTED_KEY.match(key or ""):
        return f"/{key}"
    return ""


def picture_paths(item: dict) -> list[str]:
    """Visible public paths, heading first. A hidden picture is left out."""
    _icon, paths, _heading = _public_picture_paths(item)
    return paths


def stored_pictures(item: dict) -> list[dict]:
    """Picture roles. An older list of keys treats the first as icon and heading."""
    parsed: list = []
    raw = str(item.get("images") or "")
    if raw:
        try:
            loaded = json.loads(raw)
        except json.JSONDecodeError:
            loaded = []
        if isinstance(loaded, list):
            parsed = loaded
    pictures: list[dict] = []
    for index, entry in enumerate(parsed):
        if isinstance(entry, str) and image_path(entry):
            pictures.append({"key": entry, "icon": index == 0, "heading": index == 0, "hidden": False})
            continue
        if not isinstance(entry, dict):
            continue
        key = entry.get("key")
        if not isinstance(key, str) or not image_path(key):
            continue
        hidden = bool(entry.get("hidden"))
        pictures.append(
            {
                "key": key,
                "icon": bool(entry.get("icon")) and not hidden,
                "heading": bool(entry.get("heading")) and not hidden,
                "hidden": hidden,
            }
        )
    if pictures:
        return pictures
    legacy = str(item.get("image") or "")
    if image_path(legacy):
        return [{"key": legacy, "icon": True, "heading": True, "hidden": False}]
    return []


def stored_picture_keys(value: str) -> list[str]:
    return [picture["key"] for picture in stored_pictures({"images": value})]


def encode_pictures(pictures: list[dict]) -> str:
    """Keep a plain key list when the first picture is the icon and the heading."""
    legacy = all(
        (not picture["hidden"]) and picture["icon"] is (index == 0) and picture["heading"] is (index == 0)
        for index, picture in enumerate(pictures)
    )
    if legacy:
        return json.dumps([picture["key"] for picture in pictures])
    return json.dumps(
        [
            {
                "key": picture["key"],
                "icon": picture["icon"],
                "heading": picture["heading"],
                "hidden": picture["hidden"],
            }
            for picture in pictures
        ]
    )


def picture_selection(payload: dict) -> list[dict] | None:
    """Roles for the pictures on this save. None means leave the stored pictures."""
    has_pictures = "pictures" in payload
    has_keys = "image_keys" in payload
    if has_pictures and has_keys:
        raise PostRejected("Send the pictures once.")
    if not has_pictures and not has_keys:
        return None
    if "image" in payload or "image_key" in payload:
        raise PostRejected("Send the pictures once.")
    if has_keys:
        keys = picture_request(payload) or []
        return [
            {"key": key, "icon": index == 0 and bool(keys), "heading": index == 0 and bool(keys), "hidden": False}
            for index, key in enumerate(keys)
        ]
    raw = payload.get("pictures")
    if not isinstance(raw, list) or len(raw) > MAX_PICTURES:
        raise PostRejected("Use up to 8 pictures.")
    chosen: list[dict] = []
    icons = 0
    headings = 0
    for entry in raw:
        if not isinstance(entry, dict):
            raise PostRejected("That picture could not be read.")
        key = entry.get("key")
        if not isinstance(key, str) or not key:
            raise PostRejected("That picture could not be read.")
        hidden = bool(entry.get("hidden"))
        icon = bool(entry.get("icon")) and not hidden
        heading = bool(entry.get("heading")) and not hidden
        if icon:
            icons += 1
        if heading:
            headings += 1
        chosen.append({"key": key, "icon": icon, "heading": heading, "hidden": hidden})
    if icons > 1 or headings > 1:
        raise PostRejected("Choose one icon and one heading picture.")
    return chosen


def accept_visibility(payload: object) -> tuple[str, bool]:
    if not isinstance(payload, dict):
        raise PostRejected("That article could not be read.")
    if not isinstance(payload.get("hidden"), bool):
        raise PostRejected("That article could not be read.")
    return _slug(payload.get("slug")), bool(payload["hidden"])


def _public_picture_paths(item: dict) -> tuple[str, list[str], str]:
    visible = [picture for picture in stored_pictures(item) if not picture["hidden"]]
    icon = next((picture for picture in visible if picture["icon"]), None)
    heading = next((picture for picture in visible if picture["heading"]), None)
    ordered = ([heading] if heading is not None else []) + [picture for picture in visible if picture is not heading]
    return (
        f"/{icon['key']}" if icon is not None else "",
        [f"/{picture['key']}" for picture in ordered],
        f"/{heading['key']}" if heading is not None else "",
    )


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
    """Check a picture that was uploaded to the incoming prefix and drop camera details."""
    if not _INCOMING.match(key):
        raise PostRejected("That picture could not be read.")
    extension = key[key.rfind(".") :]
    matched = next((item for item in _IMAGE_TYPES.items() if item[1][0] == extension), None)
    if matched is None or not data or len(data) > MAX_IMAGE_BYTES or not matched[1][1](data):
        raise PostRejected("Use a JPEG, PNG, or WebP picture under 5 MB.")
    cleaned = _without_camera_details(data, matched[0])
    if not cleaned or len(cleaned) > MAX_IMAGE_BYTES or not matched[1][1](cleaned):
        raise PostRejected("That picture could not be read.")
    return {"content_type": matched[0], "data": cleaned, "extension": extension, "incoming_key": key}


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
        raise PostRejected("Use a JPEG, PNG, or WebP picture under 5 MB.")
    cleaned = _without_camera_details(data, content_type)
    if not cleaned or len(cleaned) > MAX_IMAGE_BYTES or not kind[1](cleaned):
        raise PostRejected("That picture could not be read.")
    return {"content_type": content_type, "data": cleaned, "extension": kind[0]}


def _without_camera_details(data: bytes, content_type: str) -> bytes:
    """Return the same picture without camera notes, location, or other embedded text."""
    if content_type == "image/jpeg":
        return _strip_jpeg(data)
    if content_type == "image/png":
        return _strip_png(data)
    if content_type == "image/webp":
        return _strip_webp(data)
    raise PostRejected("That picture could not be read.")


def _strip_jpeg(data: bytes) -> bytes:
    if len(data) < 4 or not data.startswith(b"\xff\xd8"):
        raise PostRejected("That picture could not be read.")
    out = bytearray(b"\xff\xd8")
    index = 2
    saw_scan = False
    while index < len(data):
        if data[index] != 0xFF:
            raise PostRejected("That picture could not be read.")
        while index < len(data) and data[index] == 0xFF:
            index += 1
        if index >= len(data):
            raise PostRejected("That picture could not be read.")
        marker = data[index]
        index += 1
        if marker == 0xDA:
            out.extend(b"\xff\xda")
            out.extend(data[index:])
            saw_scan = True
            break
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            out.extend(b"\xff")
            out.append(marker)
            continue
        if marker == 0xD9:
            raise PostRejected("That picture could not be read.")
        if index + 2 > len(data):
            raise PostRejected("That picture could not be read.")
        length = int.from_bytes(data[index : index + 2], "big")
        if length < 2 or index + length > len(data):
            raise PostRejected("That picture could not be read.")
        # APP1 holds EXIF and XMP, APP13 holds IPTC, and COM is a comment.
        if marker not in {0xE1, 0xED, 0xFE}:
            out.extend(b"\xff")
            out.append(marker)
            out.extend(data[index : index + length])
        index += length
    if not saw_scan:
        raise PostRejected("That picture could not be read.")
    return bytes(out)


def _strip_png(data: bytes) -> bytes:
    signature = b"\x89PNG\r\n\x1a\n"
    if not data.startswith(signature):
        raise PostRejected("That picture could not be read.")
    drop = {b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"tIME"}
    out = bytearray(signature)
    index = len(signature)
    saw_end = False
    while index + 12 <= len(data):
        length = int.from_bytes(data[index : index + 4], "big")
        kind = data[index + 4 : index + 8]
        end = index + 12 + length
        if end > len(data):
            raise PostRejected("That picture could not be read.")
        if kind not in drop:
            out.extend(data[index:end])
        index = end
        if kind == b"IEND":
            saw_end = True
            break
    if not saw_end:
        raise PostRejected("That picture could not be read.")
    return bytes(out)


def _strip_webp(data: bytes) -> bytes:
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise PostRejected("That picture could not be read.")
    chunks = bytearray()
    index = 12
    while index + 8 <= len(data):
        kind = data[index : index + 4]
        size = int.from_bytes(data[index + 4 : index + 8], "little")
        end = index + 8 + size
        if end > len(data):
            raise PostRejected("That picture could not be read.")
        payload = data[index + 8 : end]
        index = end + (size % 2)
        if kind in {b"EXIF", b"XMP "}:
            continue
        chunks.extend(kind)
        chunks.extend(len(payload).to_bytes(4, "little"))
        chunks.extend(payload)
        if len(payload) % 2 == 1:
            chunks.append(0)
    if not chunks:
        raise PostRejected("That picture could not be read.")
    body = b"WEBP" + bytes(chunks)
    return b"RIFF" + len(body).to_bytes(4, "little") + body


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
