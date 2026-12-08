from __future__ import annotations

import base64
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

from codified.posts import (
    PostRejected,
    accept_new,
    accept_upload,
    article_view,
    claim_incoming,
    slug_for,
    summary_view,
)
from codified.prose import document_blocks

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend" / "lambda" / "enquiry"))
import enquiry_handler  # noqa: E402

NOW = datetime(2026, 11, 26, 4, 0, tzinfo=timezone.utc)
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)


class _Posts:
    def __init__(self) -> None:
        self.items: list[dict] = []

    def query(self, **kwargs):  # noqa: ANN003 - boto shape
        if kwargs.get("IndexName") == "by-slug":
            slug = kwargs["ExpressionAttributeValues"][":slug"]["S"]
            found = [item for item in self.items if item["slug"]["S"] == slug]
            return {"Items": found[:1]}
        wanted = kwargs["ExpressionAttributeValues"][":pk"]["S"]
        found = [item for item in self.items if item["pk"]["S"] == wanted]
        found.sort(key=lambda item: item["sk"]["S"], reverse=not kwargs.get("ScanIndexForward", True))
        return {"Items": found}

    def put_item(self, **kwargs):  # noqa: ANN003 - boto shape
        item = kwargs["Item"]
        self.items = [existing for existing in self.items if existing["sk"]["S"] != item["sk"]["S"]]
        self.items.append(item)

    def delete_item(self, **kwargs):  # noqa: ANN003 - boto shape
        sk = kwargs["Key"]["sk"]["S"]
        self.items = [item for item in self.items if item["sk"]["S"] != sk]


class _Images:
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

    def put(self, key: str, body: bytes, content_type: str) -> None:
        self.objects[key] = (body, content_type)

    def get(self, key: str) -> bytes:
        if key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return self.objects[key][0]

    def delete(self, key: str) -> None:
        self.objects.pop(key, None)

    def presign(self, key: str, content_type: str) -> dict[str, object]:
        return {"url": f"https://example.invalid/{key}", "fields": {"Content-Type": content_type, "key": key}}


def _admin(method: str, path: str, body: dict | None = None) -> dict:
    event: dict = {
        "requestContext": {
            "http": {"method": method, "path": path},
            "authorizer": {"jwt": {"claims": {"cognito:groups": "admin"}}},
        },
        "headers": {"content-type": "application/json"},
    }
    if body is not None:
        event["body"] = json.dumps(body)
    return event


def _public(method: str, path: str) -> dict:
    return {"requestContext": {"http": {"method": method, "path": path}}}


def _picture() -> dict[str, str]:
    return {"content_type": "image/png", "data": base64.b64encode(PNG).decode("ascii")}


@pytest.fixture(autouse=True)
def article_table(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARTICLE_TABLE", "codified-articles")


def test_an_admin_uploads_a_picture_before_the_article_is_saved() -> None:
    images = _Images()
    denied = enquiry_handler.handle(
        {"requestContext": {"http": {"method": "POST", "path": "/api/uploads"}}, "body": "{}"},
        images=images,
    )
    assert denied["statusCode"] == 401
    ticket = enquiry_handler.handle(
        _admin("POST", "/api/uploads", {"purpose": "post", "content_type": "image/png"}),
        images=images,
    )
    assert ticket["statusCode"] == 200
    body = json.loads(ticket["body"])
    assert body["key"].startswith("media/incoming/")
    assert body["fields"]["Content-Type"] == "image/png"
    images.put(body["key"], PNG, "image/png")
    created = enquiry_handler.handle(
        _admin("POST", "/api/posts", {"title": "Uploaded", "body": "The text.", "image_key": body["key"]}),
        posts=_Posts(),
        images=images,
        now=NOW,
    )
    assert created["statusCode"] == 201
    assert "media/posts/uploaded.png" in images.objects
    assert body["key"] not in images.objects
    with pytest.raises(PostRejected):
        claim_incoming(body["key"], b"not a png")
    with pytest.raises(PostRejected):
        accept_upload({"purpose": "post", "content_type": "image/gif"})


def test_a_post_is_a_title_text_and_optional_picture() -> None:
    created = accept_new({"title": "A light bulb", "body": "The first paragraph.\n\nThe rest."}, NOW)
    assert created["slug"] == "a-light-bulb"
    assert slug_for("AI's Light Bulb Moment") == "ais-light-bulb-moment"
    shown = summary_view(created)
    assert shown["standfirst"] == "The first paragraph."
    assert shown["image"] == ""
    assert "body" not in shown
    with pytest.raises(PostRejected):
        accept_new({"title": "Picture", "body": "Text", "image": {"content_type": "image/png", "data": base64.b64encode(b"not a png").decode()}}, NOW)


def test_blocks_keep_marks_as_text() -> None:
    blocks = document_blocks(["A **bold** claim and a <tag>.", "", "| Tool | Cost |", "| --- | ---: |", "| Lambda | 1 |"])
    assert blocks[0]["inlines"][1] == {"text": "bold", "bold": True}
    assert "<" in blocks[0]["inlines"][2]["text"]
    assert blocks[1]["type"] == "table"
    assert blocks[1]["align"][1] == "right"


def test_the_public_can_read_and_only_an_admin_can_publish() -> None:
    posts = _Posts()
    images = _Images()
    denied = enquiry_handler.handle(
        {"requestContext": {"http": {"method": "POST", "path": "/api/posts"}}, "body": "{}"},
        posts=posts,
        images=images,
        now=NOW,
    )
    assert denied["statusCode"] == 401
    assert posts.items == []
    created = enquiry_handler.handle(
        _admin("POST", "/api/posts", {"title": "First note", "body": "Hello.\n\nMore.", "image": _picture()}),
        posts=posts,
        images=images,
        now=NOW,
    )
    assert created["statusCode"] == 201
    assert images.objects["media/posts/first-note.png"][0] == PNG
    listed = enquiry_handler.handle(_public("GET", "/api/posts"), posts=posts, images=images)
    assert listed["headers"]["cache-control"] == "public, max-age=60"
    payload = json.loads(listed["body"])
    assert payload["articles"][0]["slug"] == "first-note"
    assert "Hello." not in listed["body"] or payload["articles"][0]["standfirst"] == "Hello."
    assert "PNG" not in listed["body"]
    one = enquiry_handler.handle(_public("GET", "/api/posts/first-note"), posts=posts, images=images)
    article = json.loads(one["body"])["article"]
    assert article["blocks"][0]["type"] == "p"
    assert article_view({"slug": "first-note", "title": "First note", "body": "Hello.", "created_at": "2026-11-26T04:00:00Z", "image": "media/posts/first-note.png"})["image"] == "/media/posts/first-note.png"
    again = enquiry_handler.handle(
        _admin("POST", "/api/posts", {"title": "First note", "body": "Again."}),
        posts=posts,
        images=images,
        now=NOW,
    )
    assert again["statusCode"] == 400
    missing = enquiry_handler.handle(_public("GET", "/api/posts/missing"), posts=posts, images=images)
    assert missing["statusCode"] == 200
    assert json.loads(missing["body"])["article"] is None


def test_an_admin_can_replace_the_text_and_remove_the_post() -> None:
    posts = _Posts()
    images = _Images()
    enquiry_handler.handle(
        _admin("POST", "/api/posts", {"title": "Kept", "body": "Original.", "image": _picture()}),
        posts=posts,
        images=images,
        now=NOW,
    )
    updated = enquiry_handler.handle(
        _admin("POST", "/api/posts/update", {"slug": "kept", "title": "Kept title", "body": "Revised."}),
        posts=posts,
        images=images,
        now=NOW,
    )
    assert updated["statusCode"] == 200
    assert posts.items[0]["body"]["S"] == "Revised."
    assert posts.items[0]["image"]["S"] == "media/posts/kept.png"
    assert posts.items[0]["slug"]["S"] == "kept"
    removed = enquiry_handler.handle(
        _admin("POST", "/api/posts/delete", {"slug": "kept"}),
        posts=posts,
        images=images,
    )
    assert removed["statusCode"] == 200
    assert posts.items == []
    assert images.objects == {}


def test_a_save_failure_does_not_echo_the_article(monkeypatch: pytest.MonkeyPatch) -> None:
    class Broken(_Posts):
        def put_item(self, **kwargs):  # noqa: ANN003
            raise ClientError({"Error": {"Code": "ProvisionedThroughputExceededException"}}, "PutItem")

    response = enquiry_handler.handle(
        _admin("POST", "/api/posts", {"title": "Secret title", "body": "Secret text."}),
        posts=Broken(),
        images=_Images(),
        now=NOW,
    )
    assert response["statusCode"] == 500
    assert "Secret" not in response["body"]
    assert "ProvisionedThroughput" not in response["body"]


def test_the_admin_article_list_is_not_the_public_cache() -> None:
    denied = enquiry_handler.handle(_public("GET", "/api/admin/posts"), posts=_Posts())
    assert denied["statusCode"] == 401
    listed = enquiry_handler.handle(_admin("GET", "/api/admin/posts"), posts=_Posts())
    assert listed["statusCode"] == 200
    assert listed["headers"]["cache-control"] == "private, no-store"


def test_extra_pictures_follow_the_text_and_the_chosen_one_is_the_icon() -> None:
    posts = _Posts()
    images = _Images()
    first = _incoming(images)
    second = _incoming(images)
    created = enquiry_handler.handle(
        _admin("POST", "/api/posts", {"title": "Two pictures", "body": "The text.", "image_keys": [first, second]}),
        posts=posts,
        images=images,
        now=NOW,
    )
    assert created["statusCode"] == 201
    stored = json.loads(posts.items[0]["images"]["S"])
    assert stored[0].endswith("/01.png")
    assert stored[1].endswith("/02.png")
    assert posts.items[0]["image"]["S"] == stored[0]
    one = json.loads(
        enquiry_handler.handle(_public("GET", "/api/posts/two-pictures"), posts=posts, images=images)["body"]
    )["article"]
    assert one["image"] == "/" + stored[0]
    assert one["images"] == ["/" + stored[0], "/" + stored[1]]
    updated = enquiry_handler.handle(
        _admin(
            "POST",
            "/api/posts/update",
            {"slug": "two-pictures", "title": "Two pictures", "body": "The text.", "image_keys": [stored[1], stored[0]]},
        ),
        posts=posts,
        images=images,
    )
    assert updated["statusCode"] == 200
    assert json.loads(updated["body"])["article"]["image"] == "/" + stored[1]
    too_many = enquiry_handler.handle(
        _admin("POST", "/api/posts/update", {"slug": "two-pictures", "title": "Two pictures", "body": "The text.", "image_keys": [first] * 9}),
        posts=posts,
        images=images,
    )
    assert too_many["statusCode"] == 400


def test_a_hidden_article_and_a_hidden_picture_stay_stored() -> None:
    posts = _Posts()
    images = _Images()
    first = _incoming(images)
    second = _incoming(images)
    created = enquiry_handler.handle(
        _admin(
            "POST",
            "/api/posts",
            {
                "title": "Roles",
                "body": "The text.",
                "pictures": [
                    {"key": first, "icon": False, "heading": True, "hidden": False},
                    {"key": second, "icon": True, "heading": False, "hidden": True},
                ],
            },
        ),
        posts=posts,
        images=images,
        now=NOW,
    )
    assert created["statusCode"] == 201
    stored = json.loads(posts.items[0]["images"]["S"])
    assert stored[1]["hidden"] is True
    assert stored[1]["icon"] is False
    assert any(key.endswith("/02.png") for key in images.objects)
    shown = json.loads(
        enquiry_handler.handle(_public("GET", "/api/posts/roles"), posts=posts, images=images)["body"]
    )["article"]
    assert shown["image"] == ""
    assert shown["heading"].endswith("/01.png")
    assert shown["images"] == [shown["heading"]]
    hidden = enquiry_handler.handle(
        _admin("POST", "/api/posts/hide", {"slug": "roles", "hidden": True}),
        posts=posts,
        images=images,
    )
    assert hidden["statusCode"] == 200
    public = json.loads(enquiry_handler.handle(_public("GET", "/api/posts"), posts=posts, images=images)["body"])
    assert public["articles"] == []
    direct = json.loads(
        enquiry_handler.handle(_public("GET", "/api/posts/roles"), posts=posts, images=images)["body"]
    )
    assert direct["article"] is None
    admin = json.loads(
        enquiry_handler.handle(_admin("GET", "/api/admin/posts"), posts=posts, images=images)["body"]
    )
    assert admin["articles"][0]["hidden"] == "true"
    assert admin["articles"][0]["body"] == "The text."
    assert any(key.endswith("/02.png") for key in images.objects)
    both = enquiry_handler.handle(
        _admin(
            "POST",
            "/api/posts/update",
            {
                "slug": "roles",
                "title": "Roles",
                "body": "The text.",
                "pictures": [
                    {"key": stored[0]["key"], "icon": True, "heading": False, "hidden": False},
                    {"key": stored[1]["key"], "icon": True, "heading": False, "hidden": False},
                ],
            },
        ),
        posts=posts,
        images=images,
    )
    assert both["statusCode"] == 400


def test_picture_uploads_use_the_regional_signature() -> None:
    config = enquiry_handler._image_store_config()
    assert config.signature_version == "s3v4"
    assert config.s3["addressing_style"] == "virtual"
    assert config.request_checksum_calculation == "when_required"


def test_camera_details_are_removed_and_five_megabytes_is_the_limit() -> None:
    import struct
    import zlib

    from io import BytesIO

    from PIL import Image

    secret = b"GPS Secret Camera"
    photo = Image.new("RGB", (8, 6), "red")
    exif = Image.Exif()
    exif[0x010F] = "Secret Camera"
    raw = BytesIO()
    photo.save(raw, format="JPEG", quality=85, exif=exif)
    jpeg = raw.getvalue()
    assert b"Secret Camera" in jpeg
    cleaned = claim_incoming("media/incoming/" + ("ab" * 16) + ".jpg", jpeg)
    assert b"Secret Camera" not in cleaned["data"]
    assert b"Exif" not in cleaned["data"]
    assert cleaned["data"].startswith(b"\xff\xd8\xff")
    reread = Image.open(BytesIO(cleaned["data"]))
    reread.load()
    assert not reread.getexif()

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    text = chunk(b"tEXt", b"Comment\x00" + secret)
    iend = PNG.rfind(b"IEND") - 4
    png = claim_incoming("media/incoming/" + ("cd" * 16) + ".png", PNG[:iend] + text + PNG[iend:])
    assert png["data"] == PNG
    assert secret not in png["data"]

    exif = b"EXIF" + struct.pack("<I", len(secret)) + secret
    if len(secret) % 2 == 1:
        exif += b"\x00"
    image = b"VP8 " + struct.pack("<I", 4) + b"data"
    body = b"WEBP" + exif + image
    webp = claim_incoming("media/incoming/" + ("ef" * 16) + ".webp", b"RIFF" + struct.pack("<I", len(body)) + body)
    assert secret not in webp["data"]
    assert webp["data"][8:12] == b"WEBP"
    assert b"VP8 " in webp["data"]

    oversized = b"\xff\xd8\xff" + b"\x00" * MAX_OVER
    with pytest.raises(PostRejected) as error:
        claim_incoming("media/incoming/" + ("ab" * 16) + ".jpg", oversized)
    assert error.value.message == "Use a JPEG, PNG, or WebP picture under 5 MB."


MAX_OVER = 5_000_001


def _incoming(images: _Images) -> str:
    ticket = json.loads(
        enquiry_handler.handle(
            _admin("POST", "/api/uploads", {"purpose": "post", "content_type": "image/png"}),
            images=images,
        )["body"]
    )
    images.put(ticket["key"], PNG, "image/png")
    return ticket["key"]
