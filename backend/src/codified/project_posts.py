"""A project is a title, a brief, and any number of screen snaps.

The projects page reads these from the same table as articles, under a
separate partition. Pictures are stored under media/projects/, which deploy
leaves in place. The first picture sits beside the title on the list. Every
picture is shown under the text on the project page.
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


def summary_view(item: dict) -> dict:
    images = _paths(item.get("images", ""))
    return {
        "slug": item["slug"],
        "title": item["title"],
        "order": str(item.get("sk", "")).split("#", 1)[0],
        "standfirst": standfirst_text(item.get("body", "")),
        "image": images[0] if images else "",
    }


def project_view(item: dict) -> dict:
    view = summary_view(item)
    body = item.get("body", "")
    view["body"] = body
    view["blocks"] = document_blocks(body.splitlines())
    view["images"] = _paths(item.get("images", ""))
    return view


def standfirst_text(body: str) -> str:
    summary, _rest = opening_paragraph(body.splitlines())
    return summary.replace("**", "")[:400]


def image_keys(slug: str, images: list[dict]) -> str:
    keys = []
    for index, image in enumerate(images, start=1):
        keys.append(f"{MEDIA_PREFIX}/{slug}/{index:02d}{image['extension']}")
    return json.dumps(keys)


def stored_keys(value: str) -> list[str]:
    if not value:
        return []
    try:
        keys = json.loads(value)
    except json.JSONDecodeError:
        return []
    if not isinstance(keys, list):
        return []
    return [key for key in keys if isinstance(key, str) and _key_ok(key)]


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


def _paths(value: str) -> list[str]:
    return ["/" + key for key in stored_keys(value)]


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
