from __future__ import annotations

import base64
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

from codified.posts import PostRejected, accept_new, article_view, slug_for, summary_view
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

    def delete(self, key: str) -> None:
        self.objects.pop(key, None)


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
