"""Serve the public site locally with the same security headers as CloudFront."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from codified.articles import load_article_sources
from codified.enquiries import (
    SAVE_FAILED_MESSAGE,
    SUCCESS_MESSAGE,
    TOO_LARGE_MESSAGE,
    EnquiryRejected,
    MAX_BODY_BYTES,
    accept_enquiry,
    accept_update,
    browser_page,
    describe_enquiry,
    enquiry_cursor,
    next_enquiry_state,
    parse_body,
)
from codified.posts import (
    MAX_IMAGE_BYTES,
    MAX_REQUEST_BYTES,
    PostRejected,
    accept_delete,
    accept_new,
    accept_update as accept_post_update,
    accept_upload,
    accept_visibility,
    admin_view,
    article_view,
    claim_incoming,
    encode_pictures,
    fresh_picture_key,
    image_key,
    is_hidden,
    is_incoming_picture,
    owns_picture,
    picture_selection,
    stored_pictures,
    summary_view,
)
from codified.project_posts import (
    MAX_REQUEST_BYTES as MAX_PROJECT_BYTES,
    accept_delete as accept_project_delete,
    accept_new as accept_project,
    accept_update as accept_project_update,
    accept_visibility as accept_project_visibility,
    admin_view as project_admin,
    encode_pictures as encode_project_pictures,
    fresh_picture_key as fresh_project_key,
    image_keys as project_image_keys,
    is_hidden as project_hidden,
    next_order,
    owns_picture as owns_project_picture,
    picture_selection as project_picture_selection,
    project_view,
    stored_keys,
    stored_pictures as stored_project_pictures,
    summary_view as project_summary,
)
from codified.projects import SNAP_SUFFIXES, load_project_sources
from codified.security_headers import SECURITY_HEADERS

CANDIDATE_PORTS = (8000, 8002, 8088, 8765, 18080)


def site_root() -> Path:
    return Path(__file__).resolve().parents[3] / "frontend" / "src"


def preview_root() -> Path:
    return Path(__file__).resolve().parents[3] / "frontend" / "previews"


def resolve_preview(url_path: str) -> Path | None:
    """Map /previews/... onto frontend/previews. Reject anything outside that folder."""
    root = preview_root().resolve()
    relative = url_path.split("?", 1)[0].removeprefix("/previews").lstrip("/")
    if relative == "":
        relative = "landing.html"
    parts = Path(relative).parts
    if not parts or any(part in ("..", "") for part in parts):
        return None
    candidate = (root / relative).resolve()
    if candidate != root and root not in candidate.parents:
        return None
    if not candidate.is_file():
        return None
    return candidate


def _preview_type(path: Path) -> str:
    return {
        ".html": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".js": "text/javascript; charset=utf-8",
        ".svg": "image/svg+xml",
    }.get(path.suffix.lower(), "application/octet-stream")


class SiteHandler(SimpleHTTPRequestHandler):
    """Static files plus the local enquiry store. Directory listings are not exposed."""

    def end_headers(self) -> None:
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def list_directory(self, path: str):  # noqa: ANN001 - stdlib signature
        self.send_error(404, "Not found")
        return None

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        if code != 404:
            super().send_error(code, message, explain)
            return
        body = (Path(self.directory) / "404.html").read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - stdlib name
        path = self.path.split("?", 1)[0]
        if path == "/api/enquiries":
            self._list_local_enquiries()
            return
        if path == "/api/admin/posts":
            self._json_response(200, {"articles": [admin_view(item) for item in _local_articles()]})
            return
        if path == "/api/posts":
            visible = [item for item in _local_articles() if not is_hidden(item)]
            self._json_response(200, {"articles": [summary_view(item) for item in visible]})
            return
        if path.startswith("/api/posts/"):
            slug = path.rsplit("/", 1)[-1]
            found = next((item for item in _local_articles() if item["slug"] == slug and not is_hidden(item)), None)
            self._json_response(200, {"article": article_view(found) if found else None})
            return
        if path.startswith("/media/posts/"):
            self._serve_media(path.removeprefix("/media/posts/"))
            return
        if path == "/api/admin/projects":
            self._json_response(200, {"projects": [project_admin(item) for item in _local_projects()]})
            return
        if path == "/api/projects":
            visible = [item for item in _local_projects() if not project_hidden(item)]
            self._json_response(200, {"projects": [project_summary(item) for item in visible]})
            return
        if path.startswith("/api/projects/"):
            slug = path.rsplit("/", 1)[-1]
            found = next((item for item in _local_projects() if item["slug"] == slug and not project_hidden(item)), None)
            self._json_response(200, {"project": project_view(found) if found else None})
            return
        if path.startswith("/media/projects/"):
            self._serve_media_file(_project_media_file(path.removeprefix("/media/projects/")))
            return
        if path.startswith("/articles/") and _article_shell(path):
            self._serve_site_file("article.html")
            return
        if path.startswith("/projects/") and _content_shell(path, "/projects/"):
            self._serve_site_file("project.html")
            return
        if path == "/previews" or path.startswith("/previews/"):
            self._serve_preview(path)
            return
        super().do_GET()

    def _serve_preview(self, url_path: str) -> None:
        candidate = resolve_preview(url_path)
        if candidate is None:
            self.send_error(404, "Not found")
            return
        body = candidate.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", _preview_type(candidate))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802 - stdlib name
        path = self.path.split("?", 1)[0]
        if path == "/api/enquiries/update":
            self._update_local_enquiry()
            return
        if path == "/api/posts":
            self._create_local_post()
            return
        if path == "/api/posts/update":
            self._update_local_post()
            return
        if path == "/api/posts/delete":
            self._delete_local_post()
            return
        if path == "/api/posts/hide":
            self._hide_local_post()
            return
        if path == "/api/projects":
            self._create_local_project()
            return
        if path == "/api/projects/update":
            self._update_local_project()
            return
        if path == "/api/projects/delete":
            self._delete_local_project()
            return
        if path == "/api/projects/hide":
            self._hide_local_project()
            return
        if path == "/api/uploads":
            self._create_local_upload()
            return
        if path != "/api/enquiries":
            self.send_error(405, "Method not allowed")
            return
        content_type = self.headers.get("Content-Type", "")
        html = "application/json" not in content_type.lower()
        raw = self._read_limited_body()
        if raw is None:
            self._enquiry_response(400, "That brief could not be read.", html)
            return
        if raw is False:
            self._enquiry_response(413, TOO_LARGE_MESSAGE, html)
            return
        try:
            enquiry = accept_enquiry(parse_body(raw.decode("utf-8"), content_type))
        except (EnquiryRejected, UnicodeDecodeError) as error:
            message = error.message if isinstance(error, EnquiryRejected) else "That brief could not be read."
            self._enquiry_response(400, message, html)
            return
        if enquiry is None:
            self._enquiry_response(200, SUCCESS_MESSAGE, html)
            return
        try:
            _save_local_enquiry(enquiry)
        except OSError:
            self._enquiry_response(500, SAVE_FAILED_MESSAGE, html)
            return
        self._enquiry_response(201, SUCCESS_MESSAGE, html)

    def do_PUT(self) -> None:  # noqa: N802 - stdlib name
        path = self.path.split("?", 1)[0]
        prefix = "/api/uploads/"
        if not path.startswith(prefix):
            self.send_error(404, "Not found")
            return
        key = path.removeprefix(prefix)
        raw = self._read_body(MAX_IMAGE_BYTES)
        if raw is None or raw is False or not raw:
            self._json_response(400, {"message": "That picture could not be read."})
            return
        try:
            claim_incoming(key, raw)
        except PostRejected as error:
            self._json_response(400, {"message": error.message})
            return
        destination = _repo() / ".local" / key
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)
        self._json_response(200, {"ok": True})

    def _create_local_upload(self) -> None:
        raw = self._read_limited_body()
        if raw is None or raw is False:
            self._json_response(400, {"message": "That picture could not be read."})
            return
        try:
            ticket = accept_upload(json.loads(raw.decode("utf-8")))
        except (UnicodeDecodeError, json.JSONDecodeError, PostRejected) as error:
            message = error.message if isinstance(error, PostRejected) else "That picture could not be read."
            self._json_response(400, {"message": message})
            return
        self._json_response(200, {"key": ticket["key"], "upload_path": f"/api/uploads/{ticket['key']}"})

    def _read_limited_body(self) -> bytes | None | bool:
        """Return the body, None when the length is unreadable, or False when it is too large."""
        return self._read_body(MAX_BODY_BYTES)

    def _read_body(self, limit: int) -> bytes | None | bool:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if length < 0 or length > limit:
            return False
        return self.rfile.read(length)

    def _serve_site_file(self, name: str) -> None:
        body = (Path(self.directory) / name).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_media(self, name: str) -> None:
        self._serve_media_file(_media_file(name))

    def _serve_media_file(self, candidate: Path | None) -> None:
        if candidate is None:
            self.send_error(404, "Not found")
            return
        body = candidate.read_bytes()
        kinds = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
        self.send_response(200)
        self.send_header("Content-Type", kinds.get(candidate.suffix.lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _post_payload(self) -> dict | None:
        raw = self._read_body(MAX_REQUEST_BYTES)
        if raw is None or raw is False:
            self._json_response(400 if raw is None else 413, {"message": "That article could not be read."})
            return None
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._json_response(400, {"message": "That article could not be read."})
            return None
        return payload if isinstance(payload, dict) else {}

    def _create_local_post(self) -> None:
        payload = self._post_payload()
        if payload is None:
            return
        try:
            record = accept_new(payload, datetime.now(timezone.utc))
            selected = picture_selection(payload)
            if selected is None:
                _attach_local_image(payload, record)
        except PostRejected as error:
            self._json_response(400, {"message": error.message})
            return
        items = _local_articles()
        if any(item["slug"] == record["slug"] for item in items) or any(
            item["slug"] == record["slug"] for item in _local_projects()
        ):
            self._json_response(400, {"message": "An article already uses that title."})
            return
        if selected is not None:
            pictures = _save_local_picture_set(record["slug"], selected, [])
        else:
            key = _save_local_image(record)
            _forget_incoming(record.get("incoming_key", ""))
            pictures = [{"key": key, "icon": True, "heading": True, "hidden": False}] if key else []
        record["hidden"] = "false"
        stored = _stored_post(record, pictures)
        items.insert(0, stored)
        _write_local_articles(items)
        self._json_response(201, {"article": summary_view(stored)})

    def _update_local_post(self) -> None:
        payload = self._post_payload()
        if payload is None:
            return
        try:
            change = accept_post_update(payload)
            selected = picture_selection(payload)
            if selected is None and "image_key" in payload:
                if "image" in payload:
                    raise PostRejected("Send the picture once.")
                change["image"] = _local_claimed(payload.get("image_key"))
                change["replace_image"] = True
        except PostRejected as error:
            self._json_response(400, {"message": error.message})
            return
        items = _local_articles()
        current = next((item for item in items if item["slug"] == change["slug"]), None)
        if current is None:
            self._json_response(400, {"message": "That article was not found."})
            return
        pictures = stored_pictures(current)
        if selected is not None:
            pictures = _save_local_picture_set(current["slug"], selected, pictures)
        elif change["replace_image"]:
            for old in pictures:
                _remove_local_image(old["key"])
            picture = change["image"]
            if picture is None:
                pictures = []
            else:
                stored_key = _save_local_image(
                    {
                        "slug": current["slug"],
                        "image_bytes": picture["data"],
                        "image_ext": picture["extension"],
                    }
                )
                _forget_incoming(picture.get("incoming_key", ""))
                pictures = [{"key": stored_key, "icon": True, "heading": True, "hidden": False}] if stored_key else []
        current.update(_stored_post({**current, "title": change["title"], "body": change["body"]}, pictures))
        _write_local_articles(items)
        self._json_response(200, {"article": summary_view(current)})

    def _delete_local_post(self) -> None:
        payload = self._post_payload()
        if payload is None:
            return
        try:
            slug = accept_delete(payload)
        except PostRejected as error:
            self._json_response(400, {"message": error.message})
            return
        items = _local_articles()
        kept = []
        for item in items:
            if item["slug"] == slug:
                for key in _local_picture_keys(item):
                    _remove_local_image(key)
            else:
                kept.append(item)
        _write_local_articles(kept)
        self._json_response(200, {"ok": True})

    def _hide_local_post(self) -> None:
        payload = self._post_payload()
        if payload is None:
            return
        try:
            slug, hidden = accept_visibility(payload)
        except PostRejected as error:
            self._json_response(400, {"message": error.message})
            return
        items = _local_articles()
        current = next((item for item in items if item["slug"] == slug), None)
        if current is None:
            self._json_response(400, {"message": "That article was not found."})
            return
        current["hidden"] = "true" if hidden else "false"
        current.update(_stored_post(current, stored_pictures(current)))
        _write_local_articles(items)
        self._json_response(200, {"ok": True, "hidden": current["hidden"]})

    def _project_payload(self) -> dict | None:
        raw = self._read_body(MAX_PROJECT_BYTES)
        if raw is None:
            self._json_response(400, {"message": "That project could not be read."})
            return None
        if raw is False:
            self._json_response(413, {"message": "That project is too large. Use fewer or smaller pictures."})
            return None
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._json_response(400, {"message": "That project could not be read."})
            return None
        return payload if isinstance(payload, dict) else {}

    def _create_local_project(self) -> None:
        payload = self._project_payload()
        if payload is None:
            return
        try:
            draft = accept_project(payload, "0000")
            selected = project_picture_selection(payload)
            if selected is None:
                _attach_local_snaps(payload, draft)
        except PostRejected as error:
            self._json_response(400, {"message": error.message})
            return
        items = _local_projects()
        if any(item["slug"] == draft["slug"] for item in items) or any(
            item["slug"] == draft["slug"] for item in _local_articles()
        ):
            self._json_response(400, {"message": "A project or article already uses that title."})
            return
        draft["sk"] = f"{next_order(items)}#{draft['slug']}"
        draft["hidden"] = "false"
        try:
            if selected is not None:
                pictures = _save_local_project_pictures(draft["slug"], selected, [])
                keys = encode_project_pictures(pictures)
            else:
                keys = _save_local_snaps(draft["slug"], draft["images"])
                for snap in draft["images"]:
                    _forget_incoming(snap.get("incoming_key", ""))
        except PostRejected as error:
            self._json_response(400, {"message": error.message})
            return
        stored = _stored_project(draft, keys)
        items.append(stored)
        items.sort(key=lambda item: item["sk"])
        _write_local_projects(items)
        self._json_response(201, {"project": project_summary(stored)})

    def _update_local_project(self) -> None:
        payload = self._project_payload()
        if payload is None:
            return
        try:
            change = accept_project_update(payload)
            selected = project_picture_selection(payload)
        except PostRejected as error:
            self._json_response(400, {"message": error.message})
            return
        items = _local_projects()
        current = next((item for item in items if item["slug"] == change["slug"]), None)
        if current is None:
            self._json_response(400, {"message": "That project was not found."})
            return
        try:
            if selected is not None:
                pictures = _save_local_project_pictures(current["slug"], selected, stored_project_pictures(current))
                keys = encode_project_pictures(pictures)
            elif change["replace_images"]:
                _remove_local_snaps(current.get("images", ""))
                keys = _save_local_snaps(current["slug"], change["images"])
                for snap in change["images"]:
                    _forget_incoming(snap.get("incoming_key", ""))
            else:
                keys = current.get("images", "")
        except PostRejected as error:
            self._json_response(400, {"message": error.message})
            return
        current["title"] = change["title"]
        current["body"] = change["body"]
        current["images"] = keys
        _write_local_projects(items)
        self._json_response(200, {"project": project_summary(current)})

    def _delete_local_project(self) -> None:
        payload = self._project_payload()
        if payload is None:
            return
        try:
            slug = accept_project_delete(payload)
        except PostRejected as error:
            self._json_response(400, {"message": error.message})
            return
        items = _local_projects()
        kept = []
        for item in items:
            if item["slug"] == slug:
                _remove_local_snaps(item.get("images", ""))
            else:
                kept.append(item)
        _write_local_projects(kept)
        self._json_response(200, {"ok": True})

    def _hide_local_project(self) -> None:
        payload = self._project_payload()
        if payload is None:
            return
        try:
            slug, hidden = accept_project_visibility(payload)
        except PostRejected as error:
            self._json_response(400, {"message": error.message})
            return
        items = _local_projects()
        current = next((item for item in items if item["slug"] == slug), None)
        if current is None:
            self._json_response(400, {"message": "That project was not found."})
            return
        current["hidden"] = "true" if hidden else "false"
        _write_local_projects(items)
        self._json_response(200, {"ok": True, "hidden": current["hidden"]})

    def _list_local_enquiries(self) -> None:
        query = parse_qs(urlsplit(self.path).query)
        supplied = query.get("cursor", [""])
        try:
            cursor = enquiry_cursor(supplied[0] if supplied else "")
        except EnquiryRejected as error:
            self._json_response(400, {"message": error.message})
            return
        rows = []
        for item in reversed(_read_local_enquiries()):
            if not all(item.get(key) for key in ("created_at", "name", "email")):
                continue
            rows.append(describe_enquiry(item))
        start = 0
        if cursor:
            found = next((index for index, row in enumerate(rows) if row["id"] == cursor), None)
            if found is None:
                self._json_response(400, {"message": "That page of briefs could not be read."})
                return
            start = found + 1
        shown = rows[start : start + 100]
        nxt = shown[-1]["id"] if start + 100 < len(rows) and shown else ""
        self._json_response(200, {"enquiries": shown, "more": bool(nxt), "next": nxt})

    def _update_local_enquiry(self) -> None:
        raw = self._read_limited_body()
        if raw is None:
            self._json_response(400, {"message": "That brief could not be read."})
            return
        if raw is False:
            self._json_response(413, {"message": TOO_LARGE_MESSAGE})
            return
        try:
            change = accept_update(raw.decode("utf-8"))
        except (EnquiryRejected, UnicodeDecodeError) as error:
            message = error.message if isinstance(error, EnquiryRejected) else "That brief could not be read."
            self._json_response(400, {"message": message})
            return
        items = _read_local_enquiries()
        current = next((item for item in items if item.get("sk") == change["id"]), None)
        if current is None:
            self._json_response(400, {"message": "That brief was not found."})
            return
        try:
            stored = next_enquiry_state(current, change)
        except EnquiryRejected as error:
            self._json_response(400, {"message": error.message})
            return
        current["status"] = stored["status"]
        current["comments"] = stored["comments"]
        try:
            _write_local_enquiries(items)
        except OSError:
            self._json_response(500, {"message": "That brief could not be updated."})
            return
        self._json_response(200, {"ok": True})

    def _json_response(self, status: int, payload: dict[str, object]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _enquiry_response(self, status: int, message: str, html: bool) -> None:
        if html:
            body = browser_page(message).encode("utf-8")
            content_type = "text/html; charset=utf-8"
        else:
            body = json.dumps({"ok": status < 400, "message": message}).encode("utf-8")
            content_type = "application/json; charset=utf-8"
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _enquiry_path() -> Path:
    configured = os.environ.get("CODIFIED_ENQUIRY_FILE", "")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[3] / ".local" / "enquiries.jsonl"


def _save_local_enquiry(enquiry: dict[str, str]) -> None:
    path = _enquiry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(enquiry, ensure_ascii=True) + "\n")


def _read_local_enquiries() -> list[dict[str, str]]:
    path = _enquiry_path()
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            rows.append({key: value for key, value in item.items() if isinstance(value, str)})
    return rows


def _write_local_enquiries(items: list[dict[str, str]]) -> None:
    path = _enquiry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(item, ensure_ascii=True) + "\n" for item in items)
    path.write_text(text, encoding="utf-8")


def _repo() -> Path:
    return Path(__file__).resolve().parents[3]


def _posts_path() -> Path:
    return _repo() / ".local" / "posts.json"


def _article_shell(url_path: str) -> bool:
    return _content_shell(url_path, "/articles/")


def _content_shell(url_path: str, prefix: str) -> bool:
    rest = url_path.removeprefix(prefix)
    if not rest or "/" in rest:
        return False
    return "." not in rest or rest.endswith(".html")


def _media_file(name: str) -> Path | None:
    if not name or "\\" in name or ".." in name or name.startswith("."):
        return None
    if "/" in name:
        if name.count("/") != 1:
            return None
        slug, file_name = name.split("/")
        if (
            not slug.replace("-", "").isalnum()
            or len(file_name) < 4
            or not file_name[:2].isdigit()
            or file_name[2:] not in {".jpg", ".png", ".webp"}
        ):
            return None
        local = _repo() / ".local" / "media" / "posts" / slug / file_name
        return local if local.is_file() else None
    local = _repo() / ".local" / "media" / "posts" / name
    if local.is_file():
        return local
    slug, dot, ext = name.rpartition(".")
    if not dot:
        return None
    folder = _repo() / "content" / "articles" / slug
    if not folder.is_dir():
        return None
    matches = [path for path in folder.iterdir() if path.is_file() and path.suffix.lower() == f".{ext.lower()}"]
    if len(matches) == 1:
        return matches[0]
    return None


def _local_articles() -> list[dict[str, str]]:
    path = _posts_path()
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            loaded = []
        if isinstance(loaded, list):
            return [item for item in loaded if isinstance(item, dict)]
    rows = []
    for source in load_article_sources(_repo() / "content" / "articles"):
        image = source["image"]
        key = ""
        if image is not None:
            suffix = ".jpg" if image.suffix.lower() == ".jpeg" else image.suffix.lower()
            key = f"media/posts/{source['slug']}{suffix}"
        rows.append(
            {
                "slug": source["slug"],
                "title": source["title"],
                "body": source["body"],
                "created_at": source["created_at"],
                "sk": f"{source['created_at']}#{source['slug']}",
                "image": key,
            }
        )
    rows.sort(key=lambda item: item["created_at"], reverse=True)
    return rows


def _write_local_articles(items: list[dict[str, str]]) -> None:
    path = _posts_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items), encoding="utf-8")


def _stored_post(record: dict, pictures: list[dict]) -> dict[str, str]:
    icon = next((picture["key"] for picture in pictures if picture["icon"] and not picture["hidden"]), "")
    return {
        "slug": record["slug"],
        "title": record["title"],
        "body": record["body"],
        "created_at": record["created_at"],
        "sk": record["sk"],
        "image": icon,
        "images": encode_pictures(pictures),
        "hidden": "true" if str(record.get("hidden") or "").lower() == "true" else "false",
    }


def _local_picture_keys(item: dict) -> list[str]:
    return [picture["key"] for picture in stored_pictures(item)]


def _save_local_picture_set(slug: str, requested: list[dict], current: list[dict]) -> list[dict]:
    current_keys = [picture["key"] for picture in current]
    taken = {picture["key"] for picture in requested if picture["key"] in current_keys and owns_picture(slug, picture["key"])}
    final: list[dict] = []
    for picture in requested:
        key = picture["key"]
        if is_incoming_picture(key):
            claimed = _local_claimed(key)
            stored = fresh_picture_key(slug, claimed["extension"], taken)
            taken.add(stored)
            path = _repo() / ".local" / stored
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(claimed["data"])
            _forget_incoming(claimed["incoming_key"])
            final.append({**picture, "key": stored})
            continue
        if key in current_keys and owns_picture(slug, key):
            final.append(picture)
            continue
        raise PostRejected("That picture could not be read.")
    kept = {picture["key"] for picture in final}
    for old in current_keys:
        if old not in kept:
            _remove_local_image(old)
    return final


def _local_claimed(key: object) -> dict:
    if not isinstance(key, str):
        raise PostRejected("That picture could not be read.")
    path = _repo() / ".local" / key
    if not path.is_file():
        raise PostRejected("That picture could not be read.")
    return claim_incoming(key, path.read_bytes())


def _attach_local_image(payload: dict, record: dict) -> None:
    if "image_key" not in payload:
        return
    if "image" in payload or "image_bytes" in record:
        raise PostRejected("Send the picture once.")
    claimed = _local_claimed(payload.get("image_key"))
    record["image_bytes"] = claimed["data"]
    record["image_type"] = claimed["content_type"]
    record["image_ext"] = claimed["extension"]
    record["incoming_key"] = claimed["incoming_key"]


def _attach_local_snaps(payload: dict, target: dict) -> None:
    if "image_keys" not in payload:
        return
    if payload.get("images"):
        raise PostRejected("Send the pictures once.")
    raw_keys = payload.get("image_keys")
    if not isinstance(raw_keys, list) or len(raw_keys) > 8:
        raise PostRejected("Use up to 8 pictures.")
    target["images"] = [_local_claimed(key) for key in raw_keys]


def _forget_incoming(key: str) -> None:
    if not key:
        return
    path = _repo() / ".local" / key
    if path.is_file():
        path.unlink()


def _save_local_image(record: dict) -> str:
    if "image_bytes" not in record:
        return ""
    key = image_key(record["slug"], record["image_ext"])
    path = _repo() / ".local" / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(record["image_bytes"])
    return key


def _remove_local_image(key: str) -> None:
    if not key.startswith("media/posts/") or ".." in key or "\\" in key:
        return
    path = _repo() / ".local" / key
    if path.is_file():
        path.unlink()


def _projects_path() -> Path:
    return _repo() / ".local" / "projects.json"


def _project_media_file(name: str) -> Path | None:
    if name.count("/") != 1 or ".." in name or "\\" in name:
        return None
    slug, file_name = name.split("/")
    local = _repo() / ".local" / "media" / "projects" / slug / file_name
    if local.is_file():
        return local
    if len(file_name) < 3 or not file_name[:2].isdigit():
        return None
    index = int(file_name[:2])
    folder = _repo() / "content" / "projects" / slug
    if not folder.is_dir():
        return None
    images = sorted(
        path for path in folder.iterdir() if path.is_file() and path.suffix.lower() in SNAP_SUFFIXES
    )
    if 1 <= index <= len(images):
        return images[index - 1]
    return None


def _local_projects() -> list[dict[str, str]]:
    path = _projects_path()
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            loaded = []
        if isinstance(loaded, list):
            rows = [item for item in loaded if isinstance(item, dict)]
            rows.sort(key=lambda item: item.get("sk", ""))
            return rows
    rows = []
    for source in load_project_sources(_repo() / "content" / "projects"):
        keys = []
        for index, image in enumerate(source["images"], start=1):
            suffix = ".jpg" if image.suffix.lower() == ".jpeg" else image.suffix.lower()
            keys.append(f"media/projects/{source['slug']}/{index:02d}{suffix}")
        rows.append(
            {
                "pk": "PROJECT",
                "sk": f"{source['order']}#{source['slug']}",
                "slug": source["slug"],
                "title": source["title"],
                "body": source["body"],
                "created_at": "",
                "images": json.dumps(keys),
            }
        )
    rows.sort(key=lambda item: item["sk"])
    return rows


def _write_local_projects(items: list[dict[str, str]]) -> None:
    path = _projects_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items), encoding="utf-8")


def _stored_project(record: dict, keys: str) -> dict[str, str]:
    return {
        "pk": "PROJECT",
        "slug": record["slug"],
        "title": record["title"],
        "body": record["body"],
        "created_at": record.get("created_at", ""),
        "sk": record["sk"],
        "images": keys,
        "hidden": "true" if str(record.get("hidden") or "").lower() == "true" else "false",
    }


def _save_local_snaps(slug: str, snaps: list[dict]) -> str:
    encoded = project_image_keys(slug, snaps)
    for key, snap in zip(json.loads(encoded), snaps):
        path = _repo() / ".local" / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(snap["data"])
    return encoded


def _remove_local_snaps(keys: str) -> None:
    for key in stored_keys(keys):
        _remove_local_project_image(key)


def _remove_local_project_image(key: str) -> None:
    if not key.startswith("media/projects/") or ".." in key or "\\" in key:
        return
    path = _repo() / ".local" / key
    if path.is_file():
        path.unlink()


def _save_local_project_pictures(slug: str, requested: list[dict], current: list[dict]) -> list[dict]:
    current_keys = [picture["key"] for picture in current]
    taken = {picture["key"] for picture in requested if picture["key"] in current_keys and owns_project_picture(slug, picture["key"])}
    final: list[dict] = []
    for picture in requested:
        key = picture["key"]
        if is_incoming_picture(key):
            claimed = _local_claimed(key)
            stored = fresh_project_key(slug, claimed["extension"], taken)
            taken.add(stored)
            path = _repo() / ".local" / stored
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(claimed["data"])
            _forget_incoming(claimed["incoming_key"])
            final.append({**picture, "key": stored})
            continue
        if key in current_keys and owns_project_picture(slug, key):
            final.append(picture)
            continue
        raise PostRejected("That picture could not be read.")
    kept = {picture["key"] for picture in final}
    for old in current_keys:
        if old not in kept:
            _remove_local_project_image(old)
    return final


def make_server(host: str, port: int) -> ThreadingHTTPServer:
    handler = partial(SiteHandler, directory=str(site_root()))
    return ThreadingHTTPServer((host, port), handler)


def choose_port(preferred: int) -> int:
    import socket

    candidates = [preferred, *[port for port in CANDIDATE_PORTS if port != preferred]]
    for port in candidates:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise OSError(
        "Windows refused every candidate port "
        f"({', '.join(str(port) for port in candidates)}). "
        "That is WinError 10013 or the port is already in use. Set CODIFIED_PORT."
    )


def main() -> None:
    host = "127.0.0.1"
    preferred = int(os.environ.get("CODIFIED_PORT", "8000"))
    port = choose_port(preferred)
    server = make_server(host, port)
    print(f"Codified local site: http://{host}:{port}", flush=True)
    print(f"Preview landing page: http://{host}:{port}/previews/landing.html", flush=True)
    print(f"Consultancy preview: http://{host}:{port}/previews/consultancy.html", flush=True)
    print(f"Preview 3: http://{host}:{port}/previews/preview-3.html", flush=True)
    print(f"Preview 4: http://{host}:{port}/previews/preview-4.html", flush=True)
    print("HTML and CSS refresh when the browser reloads. No AWS resources are created.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
