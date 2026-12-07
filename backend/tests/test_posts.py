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


def _incoming(images: _Images) -> str:
    ticket = json.loads(
        enquiry_handler.handle(
            _admin("POST", "/api/uploads", {"purpose": "post", "content_type": "image/png"}),
            images=images,
        )["body"]
    )
    images.put(ticket["key"], PNG, "image/png")
    return ticket["key"]
