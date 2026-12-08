from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

from codified.posts import PostRejected
from codified.project_posts import accept_new, project_view, summary_view
from codified.projects import load_project_sources

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend" / "lambda" / "enquiry"))
import enquiry_handler  # noqa: E402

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
        self.items = [
            existing
            for existing in self.items
            if not (existing["pk"]["S"] == item["pk"]["S"] and existing["sk"]["S"] == item["sk"]["S"])
        ]
        self.items.append(item)

    def delete_item(self, **kwargs):  # noqa: ANN003 - boto shape
        pk = kwargs["Key"]["pk"]["S"]
        sk = kwargs["Key"]["sk"]["S"]
        self.items = [item for item in self.items if not (item["pk"]["S"] == pk and item["sk"]["S"] == sk)]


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


def _admin(path: str, body: dict) -> dict:
    return {
        "requestContext": {
            "http": {"method": "POST", "path": path},
            "authorizer": {"jwt": {"claims": {"cognito:groups": "admin"}}},
        },
        "headers": {"content-type": "application/json"},
        "body": json.dumps(body),
    }


def _public(path: str) -> dict:
    return {"requestContext": {"http": {"method": "GET", "path": path}}}


def _picture() -> dict[str, str]:
    return {"content_type": "image/png", "data": base64.b64encode(PNG).decode("ascii")}


@pytest.fixture(autouse=True)
def article_table(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARTICLE_TABLE", "codified-articles")


def test_a_project_keeps_several_pictures_in_order() -> None:
    created = accept_new(
        {"title": "Harbour", "body": "The card.\n\nMore.", "images": [_picture(), _picture()]},
        "0004",
    )
    assert created["slug"] == "harbour"
    assert created["sk"] == "0004#harbour"
    shown = summary_view({**created, "images": '["media/projects/harbour/01.png","media/projects/harbour/02.png"]'})
    assert shown["image"] == "/media/projects/harbour/01.png"
    assert shown["standfirst"] == "The card."
    detail = project_view({**created, "images": '["media/projects/harbour/01.png","media/projects/harbour/02.png"]'})
    assert detail["images"] == ["/media/projects/harbour/01.png", "/media/projects/harbour/02.png"]
    assert detail["blocks"][0]["type"] == "p"
    with pytest.raises(PostRejected):
        accept_new({"title": "Too many", "body": "Text", "images": [_picture()] * 9}, "0001")


def test_projects_are_listed_in_stored_order_and_only_an_admin_can_add_one() -> None:
    posts = _Posts()
    images = _Images()
    denied = enquiry_handler.handle(
        {"requestContext": {"http": {"method": "POST", "path": "/api/projects"}}, "body": "{}"},
        posts=posts,
        images=images,
    )
    assert denied["statusCode"] == 401
    first = enquiry_handler.handle(
        _admin("/api/projects", {"title": "First build", "body": "One snap.\n\nDetail.", "images": [_picture()]}),
        posts=posts,
        images=images,
    )
    second = enquiry_handler.handle(
        _admin("/api/projects", {"title": "Second build", "body": "Two snaps.", "images": [_picture(), _picture()]}),
        posts=posts,
        images=images,
    )
    assert first["statusCode"] == 201
    assert second["statusCode"] == 201
    assert "media/projects/second-build/02.png" in images.objects
    listed = json.loads(enquiry_handler.handle(_public("/api/projects"), posts=posts, images=images)["body"])
    assert [item["slug"] for item in listed["projects"]] == ["first-build", "second-build"]
    assert listed["projects"][0]["image"] == "/media/projects/first-build/01.png"
    one = json.loads(enquiry_handler.handle(_public("/api/projects/second-build"), posts=posts, images=images)["body"])
    assert len(one["project"]["images"]) == 2
    assert one["project"]["blocks"][0]["inlines"][0]["text"] == "Two snaps."
    kept = enquiry_handler.handle(
        _admin("/api/projects/update", {"slug": "second-build", "title": "Second build", "body": "Revised text."}),
        posts=posts,
        images=images,
    )
    assert kept["statusCode"] == 200
    assert "media/projects/second-build/02.png" in images.objects
    replaced = enquiry_handler.handle(
        _admin("/api/projects/update", {"slug": "second-build", "title": "Second build", "body": "Revised text.", "images": [_picture()]}),
        posts=posts,
        images=images,
    )
    assert replaced["statusCode"] == 200
    assert "media/projects/second-build/02.png" not in images.objects
    assert "media/projects/second-build/01.png" in images.objects
    removed = enquiry_handler.handle(
        _admin("/api/projects/delete", {"slug": "second-build"}),
        posts=posts,
        images=images,
    )
    assert removed["statusCode"] == 200
    assert "media/projects/second-build/01.png" not in images.objects


def test_a_hidden_project_and_a_hidden_picture_stay_stored() -> None:
    posts = _Posts()
    images = _Images()
    first = "media/incoming/" + ("ab" * 16) + ".png"
    second = "media/incoming/" + ("cd" * 16) + ".png"
    images.objects[first] = (PNG, "image/png")
    images.objects[second] = (PNG, "image/png")
    created = enquiry_handler.handle(
        _admin(
            "/api/projects",
            {
                "title": "Picture check",
                "body": "A short project.",
                "pictures": [
                    {"key": first, "icon": True, "heading": True, "hidden": False},
                    {"key": second, "icon": True, "heading": False, "hidden": True},
                ],
            },
        ),
        posts=posts,
        images=images,
    )
    assert created["statusCode"] == 201
    shown = json.loads(enquiry_handler.handle(_public("/api/projects/picture-check"), posts=posts, images=images)["body"])
    assert shown["project"]["image"] == "/media/projects/picture-check/01.png"
    assert shown["project"]["heading"] == "/media/projects/picture-check/01.png"
    assert shown["project"]["images"] == ["/media/projects/picture-check/01.png"]
    assert "media/projects/picture-check/02.png" in images.objects
    hidden = enquiry_handler.handle(
        _admin("/api/projects/hide", {"slug": "picture-check", "hidden": True}),
        posts=posts,
        images=images,
    )
    assert hidden["statusCode"] == 200
    listed = json.loads(enquiry_handler.handle(_public("/api/projects"), posts=posts, images=images)["body"])
    assert listed["projects"] == []
    gone = json.loads(enquiry_handler.handle(_public("/api/projects/picture-check"), posts=posts, images=images)["body"])
    assert gone["project"] is None
    admin = {
        "requestContext": {
            "http": {"method": "GET", "path": "/api/admin/projects"},
            "authorizer": {"jwt": {"claims": {"cognito:groups": "admin"}}},
        }
    }
    managed = json.loads(enquiry_handler.handle(admin, posts=posts, images=images)["body"])
    assert managed["projects"][0]["hidden"] == "true"
    assert managed["projects"][0]["body"] == "A short project."
    assert "media/projects/picture-check/02.png" in images.objects
    rejected = enquiry_handler.handle(
        _admin(
            "/api/projects/update",
            {
                "slug": "picture-check",
                "title": "Picture check",
                "body": "A short project.",
                "pictures": [
                    {"key": "media/projects/picture-check/01.png", "icon": True, "heading": True, "hidden": False},
                    {"key": "media/projects/picture-check/02.png", "icon": True, "heading": False, "hidden": False},
                ],
            },
        ),
        posts=posts,
        images=images,
    )
    assert rejected["statusCode"] == 400


def test_seed_briefs_keep_their_wording_and_snaps() -> None:
    records = load_project_sources(REPO / "content" / "projects")
    by_slug = {item["slug"]: item for item in records}
    assert by_slug["mitigate"]["order"] == "0001"
    assert "Land Titles dealings and caveats" in by_slug["mitigate"]["body"]
    assert len(by_slug["mitigate"]["images"]) >= 2
    assert "Sydney water-filtration" in by_slug["atlantis-filtration"]["body"]
    assert by_slug["mystyled"]["title"] == "MyStyled"
    assert "Styled Electrical" in by_slug["mystyled"]["body"]
