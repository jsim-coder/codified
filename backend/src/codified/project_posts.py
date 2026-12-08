"""A project is a title, a brief, and up to eight screen snaps.

The projects page reads these from the same table as articles, under a
separate partition. Pictures are stored under media/projects/, which deploy
leaves in place. One picture can be the icon and one can be the heading. A
hidden picture stays stored and is left off the public page. The icon sits
beside the title on the list. The heading is the first picture under the text.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

try:
    from posts import MAX_IMAGE_BYTES, PostRejected, decode_image, slug_for
    from prose import document_blocks, opening_paragraph
except ImportError:
    from codified.posts import MAX_IMAGE_BYTES, PostRejected, decode_image, slug_for
    from codified.prose import document_blocks, opening_paragraph

_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

PARTITION = "PROJECT"
MEDIA_PREFIX = "media/projects"
MAX_SNAPS = 8
MAX_SNAP_BYTES = 4_000_000
MAX_REQUEST_BYTES = 6_000_000


def accept_new(payload: object, order: str) -> dict:
    title, body, images = _fields(payload)
    slug = slug_for(title, "Give the project a title with letters or numbers.")
    return _record(slug, title, body, order, images)


def accept_update(payload: object) -> dict:
    if not isinstance(payload, dict) or "slug" not in payload:
        raise PostRejected("That project could not be read.")
    slug = _slug(payload.get("slug"))
    title, body, images = _fields(payload)
    supplied = isinstance(payload, dict) and "images" in payload
    return {
        "slug": slug,
        "title": title,
        "body": body,
        "images": images,
        "replace_images": supplied,
    }


def accept_delete(payload: object) -> str:
    if not isinstance(payload, dict):
        raise PostRejected("That project could not be read.")
    return _slug(payload.get("slug"))


def next_order(items: list[dict]) -> str:
    highest = 0
    for item in items:
        head = str(item.get("sk", "")).split("#", 1)[0]
        if head.isdigit():
            highest = max(highest, int(head))
    return f"{highest + 1:04d}"


def is_hidden(item: dict) -> bool:
    return str(item.get("hidden") or "").lower() == "true"


def summary_view(item: dict) -> dict:
    icon, _paths, _heading = _public_picture_paths(item)
    return {
        "slug": item["slug"],
        "title": item["title"],
        "order": str(item.get("sk", "")).split("#", 1)[0],
        "created_at": item.get("created_at", ""),
        "standfirst": standfirst_text(item.get("body", "")),
        "image": icon,
        "hidden": "true" if is_hidden(item) else "false",
    }


def project_view(item: dict) -> dict:
    view = summary_view(item)
    body = item.get("body", "")
    _icon, paths, heading = _public_picture_paths(item)
    view["body"] = body
    view["blocks"] = document_blocks(body.splitlines())
    view["heading"] = heading
    view["images"] = paths
    return view


def admin_view(item: dict) -> dict:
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


def standfirst_text(body: str) -> str:
    summary, _rest = opening_paragraph(body.splitlines())
    return summary.replace("**", "")[:400]


def image_keys(slug: str, images: list[dict]) -> str:
    keys = []
    for index, image in enumerate(images, start=1):
        keys.append(f"{MEDIA_PREFIX}/{slug}/{index:02d}{image['extension']}")
    return json.dumps(keys)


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
        if isinstance(entry, str) and _key_ok(entry):
            pictures.append({"key": entry, "icon": index == 0, "heading": index == 0, "hidden": False})
            continue
        if not isinstance(entry, dict):
            continue
        key = entry.get("key")
        if not isinstance(key, str) or not _key_ok(key):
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
    return pictures


def stored_keys(value: str) -> list[str]:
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
    """Roles for the pictures on this save. None means the caller sent picture bytes, or none."""
    has_pictures = "pictures" in payload
    has_keys = "image_keys" in payload
    if has_pictures and (has_keys or "images" in payload):
        raise PostRejected("Send the pictures once.")
    if has_keys and "images" in payload:
        raise PostRejected("Send the pictures once.")
    if not has_pictures and not has_keys:
        return None
    if has_keys:
        raw_keys = payload.get("image_keys")
        if not isinstance(raw_keys, list) or len(raw_keys) > MAX_SNAPS:
            raise PostRejected(f"Use up to {MAX_SNAPS} pictures.")
        keys = []
        for key in raw_keys:
            if not isinstance(key, str) or not key:
                raise PostRejected("That picture could not be read.")
            keys.append(key)
        return [
            {"key": key, "icon": index == 0 and bool(keys), "heading": index == 0 and bool(keys), "hidden": False}
            for index, key in enumerate(keys)
        ]
    raw = payload.get("pictures")
    if not isinstance(raw, list) or len(raw) > MAX_SNAPS:
        raise PostRejected(f"Use up to {MAX_SNAPS} pictures.")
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
    if not isinstance(payload, dict) or not isinstance(payload.get("hidden"), bool):
        raise PostRejected("That project could not be read.")
    return _slug(payload.get("slug")), bool(payload["hidden"])


def owns_picture(slug: str, key: str) -> bool:
    return _key_ok(key) and key.startswith(f"{MEDIA_PREFIX}/{slug}/")


def fresh_picture_key(slug: str, extension: str, taken: set[str]) -> str:
    for number in range(1, MAX_SNAPS + 1):
        key = f"{MEDIA_PREFIX}/{slug}/{number:02d}{extension}"
        if key not in taken:
            return key
    raise PostRejected(f"Use up to {MAX_SNAPS} pictures.")


def _record(slug: str, title: str, body: str, order: str, images: list[dict]) -> dict:
    return {
        "pk": PARTITION,
        "sk": f"{order}#{slug}",
        "slug": slug,
        "title": title,
        "body": body,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "images": images,
    }


def _fields(payload: object) -> tuple[str, str, list[dict]]:
    if not isinstance(payload, dict):
        raise PostRejected("That project could not be read.")
    title = payload.get("title")
    body = payload.get("body")
    if not isinstance(title, str) or not title.strip():
        raise PostRejected("Add a title.")
    if not isinstance(body, str) or not body.strip():
        raise PostRejected("Add the project text.")
    if len(title.strip()) > 140:
        raise PostRejected("Keep the title shorter.")
    if len(body.strip()) > 8_000:
        raise PostRejected("Keep the project shorter.")
    images = _images(payload.get("images")) if "images" in payload else []
    return title.strip(), body.strip(), images


def _images(value: object) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise PostRejected("The pictures could not be read.")
    if len(value) > MAX_SNAPS:
        raise PostRejected(f"Use up to {MAX_SNAPS} pictures.")
    images = []
    total = 0
    for entry in value:
        image = decode_image(entry)
        if image is None:
            raise PostRejected("Each picture must be a JPEG, PNG, or WebP.")
        total += len(image["data"])
        if len(image["data"]) > MAX_IMAGE_BYTES or total > MAX_SNAP_BYTES:
            raise PostRejected("One of those pictures is too large.")
        images.append(image)
    return images


def _slug(value: object) -> str:
    if not isinstance(value, str) or not _SLUG.match(value):
        raise PostRejected("That project could not be read.")
    return value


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


def _key_ok(key: str) -> bool:
    if not key.startswith(MEDIA_PREFIX + "/") or ".." in key:
        return False
    rest = key[len(MEDIA_PREFIX) + 1 :]
    if rest.count("/") != 1:
        return False
    folder, name = rest.split("/")
    if not folder.replace("-", "").isalnum() or not name[:2].isdigit():
        return False
    return name[2:] in {".jpg", ".png", ".webp"}
