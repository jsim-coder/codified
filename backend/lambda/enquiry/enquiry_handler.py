"""Save a brief, email the admin, and list briefs for a signed-in admin.

The deployment zip contains this file, a copy of enquiries.py, and
acknowledgement.txt. Tests import codified.enquiries when that copy is not
beside this module.
"""

from __future__ import annotations

import base64
import json
import os

from botocore.exceptions import ClientError

try:
    from enquiries import (
        SAVE_FAILED_MESSAGE,
        SUCCESS_MESSAGE,
        TOO_LARGE_MESSAGE,
        EnquiryRejected,
        MAX_BODY_BYTES,
        accept_enquiry,
        accept_update,
        alert_text,
        browser_page,
        describe_enquiry,
        enquiry_cursor,
        next_enquiry_state,
        parse_body,
    )
    from posts import (
        MAX_IMAGE_BYTES,
        MAX_REQUEST_BYTES,
        PARTITION,
        SLUG_INDEX,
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
    from project_posts import (  # type: ignore
        MAX_REQUEST_BYTES as MAX_PROJECT_BYTES,
        PARTITION as PROJECT_PARTITION,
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
except ImportError:
    from codified.enquiries import (
        SAVE_FAILED_MESSAGE,
        SUCCESS_MESSAGE,
        TOO_LARGE_MESSAGE,
        EnquiryRejected,
        MAX_BODY_BYTES,
        accept_enquiry,
        accept_update,
        alert_text,
        browser_page,
        describe_enquiry,
        enquiry_cursor,
        next_enquiry_state,
        parse_body,
    )
    from codified.posts import (
        MAX_IMAGE_BYTES,
        MAX_REQUEST_BYTES,
        PARTITION,
        SLUG_INDEX,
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
        PARTITION as PROJECT_PARTITION,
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

LIST_LIMIT = 100
LIST_UNAUTHORISED = "Sign in as an admin to view briefs."
LIST_FAILED = "The brief list could not be loaded."
UPDATE_FAILED = "That brief could not be updated."
UPDATE_MISSING = "That brief was not found."

_dynamodb = None
_ses = None
_s3 = None


def handler(event, context):  # noqa: ANN001 - Lambda signature
    return handle(event)


def handle(event, table=None, mailer=None, now=None, posts=None, images=None):  # noqa: ANN001 - injected fakes in tests
    path = _path(event).rstrip("/")
    if path == "/api/uploads":
        return _create_upload(event, images)
    if path == "/api/posts" or path.startswith("/api/posts/") or path == "/api/admin/posts":
        return _posts(event, path, posts, images, now)
    if path == "/api/projects" or path.startswith("/api/projects/") or path == "/api/admin/projects":
        return _projects(event, path, posts, images, now)
    if _method(event) == "GET":
        return _list_enquiries(event, table)
    if _path(event).rstrip("/") == "/api/enquiries/update":
        return _update_enquiry(event, table, now)

    headers = event.get("headers") or {}
    content_type = _header(headers, "content-type")
    html = "application/json" not in content_type.lower()
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8", errors="replace")
    if len(raw.encode("utf-8")) > MAX_BODY_BYTES:
        return _response(413, TOO_LARGE_MESSAGE, html)

    try:
        enquiry = accept_enquiry(parse_body(raw, content_type), now=now)
    except EnquiryRejected as error:
        return _response(400, error.message, html)
    if enquiry is None:
        return _response(200, SUCCESS_MESSAGE, html)

    try:
        _put_enquiry(enquiry, table)
    except ClientError as error:
        print(f"enquiry save failed code={_error_code(error)}")
        return _response(500, SAVE_FAILED_MESSAGE, html)

    _send_alert(enquiry, mailer)
    return _response(201, SUCCESS_MESSAGE, html)


def _create_upload(event, images) -> dict[str, object]:  # noqa: ANN001
    if not _is_admin(event):
        return _json(401, {"message": POST_UNAUTHORISED})
    raw = _raw_body(event)
    if len(raw.encode("utf-8")) > MAX_BODY_BYTES:
        return _json(413, {"message": "That picture could not be read."})
    try:
        payload = json.loads(raw) if raw else {}
        ticket = accept_upload(payload)
    except (json.JSONDecodeError, PostRejected) as error:
        message = error.message if isinstance(error, PostRejected) else "That picture could not be read."
        return _json(400, {"message": message})
    store = images if images is not None else _s3_images()
    signed = store.presign(ticket["key"], ticket["content_type"])
    return _json(200, {"key": ticket["key"], "upload_url": signed["url"], "fields": signed["fields"]})


POST_UNAUTHORISED = "Sign in as an admin to post an article."
POST_FAILED = "That article could not be saved."
POST_MISSING = "That article was not found."
PROJECT_UNAUTHORISED = "Sign in as an admin to add a project."
PROJECT_FAILED = "That project could not be saved."
PROJECT_TOO_LARGE = "That project is too large. Use fewer or smaller pictures."


def _posts(event, path: str, posts, images, now) -> dict[str, object]:  # noqa: ANN001 - injected fakes in tests
    method = _method(event)
    if path == "/api/posts" and method == "GET":
        return _list_posts(posts)
    if path == "/api/admin/posts" and method == "GET":
        return _list_posts_for_admin(event, posts)
    if path.startswith("/api/posts/") and method == "GET" and path.count("/") == 3:
        return _get_post(posts, path.rsplit("/", 1)[-1])
    if not _is_admin(event):
        return _json(401, {"message": POST_UNAUTHORISED})
    raw = _raw_body(event)
    if len(raw.encode("utf-8")) > MAX_REQUEST_BYTES:
        return _json(413, {"message": "That article is too large."})
    try:
        payload = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return _json(400, {"message": "That article could not be read."})
    if path == "/api/posts" and method == "POST":
        return _create_post(posts, images, payload, now)
    if path == "/api/posts/update" and method == "POST":
        return _change_post(posts, images, payload)
    if path == "/api/posts/delete" and method == "POST":
        return _delete_post(posts, images, payload)
    if path == "/api/posts/hide" and method == "POST":
        return _hide_post(posts, payload)
    return _json(400, {"message": "That article could not be read."})


def _list_posts(posts) -> dict[str, object]:  # noqa: ANN001
    try:
        rows = [summary_view(item) for item in _article_items(posts) if not is_hidden(item)]
    except ClientError as error:
        print(f"article list failed code={_error_code(error)}")
        return _json(500, {"message": POST_FAILED})
    return _public_json(200, {"articles": rows})


def _list_posts_for_admin(event, posts) -> dict[str, object]:  # noqa: ANN001
    """The same list, unread from the public cache, so a new article shows at once."""
    if not _is_admin(event):
        return _json(401, {"message": POST_UNAUTHORISED})
    try:
        rows = [admin_view(item) for item in _article_items(posts)]
    except ClientError as error:
        print(f"article list failed code={_error_code(error)}")
        return _json(500, {"message": POST_FAILED})
    response = _json(200, {"articles": rows})
    response["headers"]["cache-control"] = "private, no-store"
    return response


def _article_items(posts) -> list[dict[str, str]]:  # noqa: ANN001
    result = _query_posts(posts)
    rows = []
    for raw in result.get("Items", []):
        item = _string_item(raw)
        if item.get("slug") and item.get("title") and item.get("created_at"):
            rows.append(item)
    return rows


def _get_post(posts, slug: str) -> dict[str, object]:  # noqa: ANN001
    try:
        item = _post_by_slug(posts, slug)
    except ClientError as error:
        print(f"article read failed code={_error_code(error)}")
        return _json(500, {"message": POST_FAILED})
    if item is None or is_hidden(item):
        return _public_json(200, {"article": None})
    return _public_json(200, {"article": article_view(item)})


def _create_post(posts, images, payload, now) -> dict[str, object]:  # noqa: ANN001
    if now is None:
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
    try:
        record = accept_new(payload, now)
        selected = picture_selection(payload)
        if selected is None:
            _attach_incoming_image(images, payload, record)
    except PostRejected as error:
        return _json(400, {"message": error.message})
    try:
        if _item_by_slug(posts, record["slug"]) is not None:
            return _json(400, {"message": "An article already uses that title."})
        if selected is not None:
            pictures = _store_picture_set(images, record["slug"], selected, [])
        else:
            key = _store_image(images, record)
            pictures = [{"key": key, "icon": True, "heading": True, "hidden": False}] if key else []
        record["hidden"] = "false"
        _put_post(posts, record, pictures)
    except PostRejected as error:
        return _json(400, {"message": error.message})
    except ClientError as error:
        print(f"article save failed code={_error_code(error)}")
        return _json(500, {"message": POST_FAILED})
    return _json(201, {"article": summary_view(_shown_post(record, pictures))})


def _change_post(posts, images, payload) -> dict[str, object]:  # noqa: ANN001
    try:
        change = accept_post_update(payload)
        selected = picture_selection(payload)
        if selected is not None:
            change["pictures"] = selected
            change["replace_pictures"] = True
        elif "image_key" in payload:
            if "image" in payload:
                raise PostRejected("Send the picture once.")
            change["image"] = _claimed_incoming(images, payload.get("image_key"))
            change["replace_image"] = True
    except PostRejected as error:
        return _json(400, {"message": error.message})
    try:
        current = _post_by_slug(posts, change["slug"])
        if current is None:
            return _json(400, {"message": POST_MISSING})
        pictures = stored_pictures(current)
        if change.get("replace_pictures"):
            pictures = _store_picture_set(images, current["slug"], change["pictures"], pictures)
        elif change["replace_image"]:
            for old in pictures:
                _delete_image(images, old["key"])
            picture = change["image"]
            if picture is None:
                pictures = []
            else:
                stored = _store_image(
                    images,
                    {
                        "slug": current["slug"],
                        "image_bytes": picture["data"],
                        "image_ext": picture["extension"],
                        "image_type": picture["content_type"],
                        "incoming_key": picture.get("incoming_key", ""),
                    },
                )
                pictures = [{"key": stored, "icon": True, "heading": True, "hidden": False}] if stored else []
        saved = {**current, "title": change["title"], "body": change["body"]}
        _put_post(posts, saved, pictures)
    except PostRejected as error:
        return _json(400, {"message": error.message})
    except ClientError as error:
        print(f"article update failed code={_error_code(error)}")
        return _json(500, {"message": POST_FAILED})
    return _json(200, {"article": summary_view(_shown_post(saved, pictures))})


def _delete_post(posts, images, payload) -> dict[str, object]:  # noqa: ANN001
    try:
        slug = accept_delete(payload)
    except PostRejected as error:
        return _json(400, {"message": error.message})
    try:
        current = _post_by_slug(posts, slug)
        if current is None:
            return _json(200, {"ok": True})
        for picture in stored_pictures(current):
            _delete_image(images, picture["key"])
        client = posts if posts is not None else _dynamodb_client()
        client.delete_item(
            TableName=os.environ["ARTICLE_TABLE"],
            Key={"pk": {"S": PARTITION}, "sk": {"S": current["sk"]}},
        )
    except ClientError as error:
        print(f"article delete failed code={_error_code(error)}")
        return _json(500, {"message": POST_FAILED})
    return _json(200, {"ok": True})


def _hide_post(posts, payload) -> dict[str, object]:  # noqa: ANN001
    try:
        slug, hidden = accept_visibility(payload)
    except PostRejected as error:
        return _json(400, {"message": error.message})
    try:
        current = _post_by_slug(posts, slug)
        if current is None:
            return _json(400, {"message": POST_MISSING})
        current["hidden"] = "true" if hidden else "false"
        _put_post(posts, current, stored_pictures(current))
    except ClientError as error:
        print(f"article hide failed code={_error_code(error)}")
        return _json(500, {"message": POST_FAILED})
    return _json(200, {"ok": True, "hidden": current["hidden"]})


def _query_posts(posts):  # noqa: ANN001
    client = posts if posts is not None else _dynamodb_client()
    return client.query(
        TableName=os.environ["ARTICLE_TABLE"],
        KeyConditionExpression="pk = :pk",
        ExpressionAttributeValues={":pk": {"S": PARTITION}},
        ScanIndexForward=False,
        Limit=50,
    )


def _item_by_slug(posts, slug: str) -> dict[str, str] | None:  # noqa: ANN001
    if not slug:
        return None
    client = posts if posts is not None else _dynamodb_client()
    result = client.query(
        TableName=os.environ["ARTICLE_TABLE"],
        IndexName=SLUG_INDEX,
        KeyConditionExpression="slug = :slug",
        ExpressionAttributeValues={":slug": {"S": slug}},
        Limit=1,
    )
    items = result.get("Items", [])
    if not items:
        return None
    item = _string_item(items[0])
    if not item.get("sk"):
        return None
    return item


def _post_by_slug(posts, slug: str) -> dict[str, str] | None:  # noqa: ANN001
    item = _item_by_slug(posts, slug)
    if item is None or item.get("pk") not in ("", PARTITION):
        return None
    return item


def _put_post(posts, record: dict, pictures: list[dict]) -> None:  # noqa: ANN001
    client = posts if posts is not None else _dynamodb_client()
    icon = next((picture["key"] for picture in pictures if picture["icon"] and not picture["hidden"]), "")
    item = {
        "pk": {"S": PARTITION},
        "sk": {"S": record["sk"]},
        "slug": {"S": record["slug"]},
        "title": {"S": record["title"]},
        "body": {"S": record["body"]},
        "created_at": {"S": record["created_at"]},
        "image": {"S": icon},
        "images": {"S": encode_pictures(pictures)},
        "hidden": {"S": "true" if str(record.get("hidden") or "").lower() == "true" else "false"},
    }
    client.put_item(TableName=os.environ["ARTICLE_TABLE"], Item=item)


def _shown_post(record: dict, pictures: list[dict]) -> dict:
    icon = next((picture["key"] for picture in pictures if picture["icon"] and not picture["hidden"]), "")
    return {**record, "image": icon, "images": encode_pictures(pictures)}


def _store_picture_set(images, slug: str, requested: list[dict], current: list[dict]) -> list[dict]:  # noqa: ANN001
    """Keep every requested picture, including one marked hidden."""
    store = images if images is not None else _s3_images()
    current_keys = [picture["key"] for picture in current]
    taken = {picture["key"] for picture in requested if picture["key"] in current_keys and owns_picture(slug, picture["key"])}
    final: list[dict] = []
    for picture in requested:
        key = picture["key"]
        if is_incoming_picture(key):
            claimed = _claimed_incoming(images, key)
            stored = fresh_picture_key(slug, claimed["extension"], taken)
            taken.add(stored)
            store.put(stored, claimed["data"], claimed["content_type"])
            store.delete(claimed["incoming_key"])
            final.append({**picture, "key": stored})
            continue
        if key in current_keys and owns_picture(slug, key):
            final.append(picture)
            continue
        raise PostRejected("That picture could not be read.")
    kept = {picture["key"] for picture in final}
    for old in current_keys:
        if old not in kept:
            _delete_image(images, old)
    return final


def _store_image(images, record: dict) -> str:  # noqa: ANN001
    if "image_bytes" not in record:
        return ""
    key = image_key(record["slug"], record["image_ext"])
    store = images if images is not None else _s3_images()
    store.put(key, record["image_bytes"], record["image_type"])
    incoming = record.get("incoming_key") or ""
    if incoming:
        store.delete(incoming)
    return key


def _delete_image(images, key: str) -> None:  # noqa: ANN001
    if not key:
        return
    store = images if images is not None else _s3_images()
    store.delete(key)


def _projects(event, path: str, posts, images, now) -> dict[str, object]:  # noqa: ANN001
    del now
    method = _method(event)
    if path == "/api/projects" and method == "GET":
        return _list_projects(posts)
    if path == "/api/admin/projects" and method == "GET":
        return _list_projects_for_admin(event, posts)
    if path.startswith("/api/projects/") and method == "GET" and path.count("/") == 3:
        return _get_project(posts, path.rsplit("/", 1)[-1])
    if not _is_admin(event):
        return _json(401, {"message": PROJECT_UNAUTHORISED})
    raw = _raw_body(event)
    if len(raw.encode("utf-8")) > MAX_PROJECT_BYTES:
        return _json(413, {"message": PROJECT_TOO_LARGE})
    try:
        payload = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return _json(400, {"message": "That project could not be read."})
    if path == "/api/projects" and method == "POST":
        return _create_project(posts, images, payload)
    if path == "/api/projects/update" and method == "POST":
        return _change_project(posts, images, payload)
    if path == "/api/projects/delete" and method == "POST":
        return _delete_project(posts, images, payload)
    if path == "/api/projects/hide" and method == "POST":
        return _hide_project(posts, payload)
    return _json(400, {"message": "That project could not be read."})


def _list_projects(posts) -> dict[str, object]:  # noqa: ANN001
    try:
        result = _query_projects(posts)
    except ClientError as error:
        print(f"project list failed code={_error_code(error)}")
        return _json(500, {"message": PROJECT_FAILED})
    rows = []
    for raw in result.get("Items", []):
        item = _string_item(raw)
        if item.get("slug") and item.get("title") and not project_hidden(item):
            rows.append(project_summary(item))
    return _public_json(200, {"projects": rows})


def _list_projects_for_admin(event, posts) -> dict[str, object]:  # noqa: ANN001
    if not _is_admin(event):
        return _json(401, {"message": PROJECT_UNAUTHORISED})
    try:
        result = _query_projects(posts)
    except ClientError as error:
        print(f"project list failed code={_error_code(error)}")
        return _json(500, {"message": PROJECT_FAILED})
    rows = []
    for raw in result.get("Items", []):
        item = _string_item(raw)
        if item.get("slug") and item.get("title"):
            rows.append(project_admin(item))
    response = _json(200, {"projects": rows})
    response["headers"]["cache-control"] = "private, no-store"
    return response


def _get_project(posts, slug: str) -> dict[str, object]:  # noqa: ANN001
    try:
        item = _project_by_slug(posts, slug)
    except ClientError as error:
        print(f"project read failed code={_error_code(error)}")
        return _json(500, {"message": PROJECT_FAILED})
    if item is None or project_hidden(item):
        return _public_json(200, {"project": None})
    return _public_json(200, {"project": project_view(item)})


def _create_project(posts, images, payload) -> dict[str, object]:  # noqa: ANN001
    try:
        draft = accept_project(payload, "0000")
        selected = project_picture_selection(payload)
        if selected is None:
            _attach_incoming_snaps(images, payload, draft)
    except PostRejected as error:
        return _json(400, {"message": error.message})
    try:
        if _item_by_slug(posts, draft["slug"]) is not None:
            return _json(400, {"message": "A project or article already uses that title."})
        listed = _query_projects(posts)
        order = next_order([_string_item(raw) for raw in listed.get("Items", [])])
        draft["sk"] = f"{order}#{draft['slug']}"
        draft["hidden"] = "false"
        if selected is not None:
            pictures = _store_project_pictures(images, draft["slug"], selected, [])
            keys = encode_project_pictures(pictures)
        else:
            keys = _store_snaps(images, draft["slug"], draft["images"])
        _put_project(posts, draft, keys)
    except PostRejected as error:
        return _json(400, {"message": error.message})
    except ClientError as error:
        print(f"project save failed code={_error_code(error)}")
        return _json(500, {"message": PROJECT_FAILED})
    return _json(201, {"project": project_summary({**draft, "images": keys})})


def _change_project(posts, images, payload) -> dict[str, object]:  # noqa: ANN001
    try:
        change = accept_project_update(payload)
        selected = project_picture_selection(payload)
    except PostRejected as error:
        return _json(400, {"message": error.message})
    try:
        current = _project_by_slug(posts, change["slug"])
        if current is None:
            return _json(400, {"message": "That project was not found."})
        if selected is not None:
            pictures = _store_project_pictures(images, current["slug"], selected, stored_project_pictures(current))
            keys = encode_project_pictures(pictures)
        elif change["replace_images"]:
            for key in stored_keys(current.get("images", "")):
                _delete_image(images, key)
            keys = _store_snaps(images, current["slug"], change["images"])
        else:
            keys = current.get("images", "")
        saved = {**current, "title": change["title"], "body": change["body"]}
        _put_project(posts, saved, keys)
    except PostRejected as error:
        return _json(400, {"message": error.message})
    except ClientError as error:
        print(f"project update failed code={_error_code(error)}")
        return _json(500, {"message": PROJECT_FAILED})
    return _json(200, {"project": project_summary({**saved, "images": keys})})


def _delete_project(posts, images, payload) -> dict[str, object]:  # noqa: ANN001
    try:
        slug = accept_project_delete(payload)
    except PostRejected as error:
        return _json(400, {"message": error.message})
    try:
        current = _project_by_slug(posts, slug)
        if current is None:
            return _json(200, {"ok": True})
        for key in stored_keys(current.get("images", "")):
            _delete_image(images, key)
        client = posts if posts is not None else _dynamodb_client()
        client.delete_item(
            TableName=os.environ["ARTICLE_TABLE"],
            Key={"pk": {"S": PROJECT_PARTITION}, "sk": {"S": current["sk"]}},
        )
    except ClientError as error:
        print(f"project delete failed code={_error_code(error)}")
        return _json(500, {"message": PROJECT_FAILED})
    return _json(200, {"ok": True})


def _hide_project(posts, payload) -> dict[str, object]:  # noqa: ANN001
    try:
        slug, hidden = accept_project_visibility(payload)
    except PostRejected as error:
        return _json(400, {"message": error.message})
    try:
        current = _project_by_slug(posts, slug)
        if current is None:
            return _json(400, {"message": "That project was not found."})
        current["hidden"] = "true" if hidden else "false"
        _put_project(posts, current, current.get("images", ""))
    except ClientError as error:
        print(f"project hide failed code={_error_code(error)}")
        return _json(500, {"message": PROJECT_FAILED})
    return _json(200, {"ok": True, "hidden": current["hidden"]})


def _query_projects(posts):  # noqa: ANN001
    client = posts if posts is not None else _dynamodb_client()
    return client.query(
        TableName=os.environ["ARTICLE_TABLE"],
        KeyConditionExpression="pk = :pk",
        ExpressionAttributeValues={":pk": {"S": PROJECT_PARTITION}},
        ScanIndexForward=True,
        Limit=50,
    )


def _project_by_slug(posts, slug: str) -> dict[str, str] | None:  # noqa: ANN001
    item = _item_by_slug(posts, slug)
    if item is None or item.get("pk") != PROJECT_PARTITION:
        return None
    return item


def _put_project(posts, record: dict, keys: str) -> None:  # noqa: ANN001
    client = posts if posts is not None else _dynamodb_client()
    client.put_item(
        TableName=os.environ["ARTICLE_TABLE"],
        Item={
            "pk": {"S": PROJECT_PARTITION},
            "sk": {"S": record["sk"]},
            "slug": {"S": record["slug"]},
            "title": {"S": record["title"]},
            "body": {"S": record["body"]},
            "created_at": {"S": record.get("created_at", "")},
            "images": {"S": keys},
            "hidden": {"S": "true" if str(record.get("hidden") or "").lower() == "true" else "false"},
        },
    )


def _store_project_pictures(images, slug: str, requested: list[dict], current: list[dict]) -> list[dict]:  # noqa: ANN001
    """Keep every requested picture, including one marked hidden."""
    store = images if images is not None else _s3_images()
    current_keys = [picture["key"] for picture in current]
    taken = {picture["key"] for picture in requested if picture["key"] in current_keys and owns_project_picture(slug, picture["key"])}
    final: list[dict] = []
    for picture in requested:
        key = picture["key"]
        if is_incoming_picture(key):
            claimed = _claimed_incoming(images, key)
            stored = fresh_project_key(slug, claimed["extension"], taken)
            taken.add(stored)
            store.put(stored, claimed["data"], claimed["content_type"])
            store.delete(claimed["incoming_key"])
            final.append({**picture, "key": stored})
            continue
        if key in current_keys and owns_project_picture(slug, key):
            final.append(picture)
            continue
        raise PostRejected("That picture could not be read.")
    kept = {picture["key"] for picture in final}
    for old in current_keys:
        if old not in kept:
            _delete_image(images, old)
    return final


def _store_snaps(images, slug: str, snaps: list[dict]) -> str:  # noqa: ANN001
    encoded = project_image_keys(slug, snaps)
    if not snaps:
        return encoded
    store = images if images is not None else _s3_images()
    for key, snap in zip(json.loads(encoded), snaps):
        store.put(key, snap["data"], snap["content_type"])
        incoming = snap.get("incoming_key") or ""
        if incoming:
            store.delete(incoming)
    return encoded


class _S3Images:
    def __init__(self, client, bucket: str) -> None:  # noqa: ANN001
        self.client = client
        self.bucket = bucket

    def put(self, key: str, body: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=body, ContentType=content_type)

    def get(self, key: str) -> bytes:
        response = self.client.get_object(Bucket=self.bucket, Key=key)
        return response["Body"].read()

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def presign(self, key: str, content_type: str) -> dict[str, object]:
        signed = self.client.generate_presigned_post(
            Bucket=self.bucket,
            Key=key,
            Fields={"Content-Type": content_type, "success_action_status": "201"},
            Conditions=[
                {"Content-Type": content_type},
                {"success_action_status": "201"},
                ["content-length-range", 1, MAX_IMAGE_BYTES],
            ],
            ExpiresIn=60,
        )
        return {"url": signed["url"], "fields": signed["fields"]}


def _image_store_config():
    """Sign picture uploads for the regional bucket address the page is allowed to contact."""
    from botocore.config import Config

    return Config(
        signature_version="s3v4",
        s3={"addressing_style": "virtual"},
        request_checksum_calculation="when_required",
        response_checksum_validation="when_required",
    )


def _s3_images() -> _S3Images:
    global _s3
    if _s3 is None:
        import boto3

        region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
        _s3 = boto3.client("s3", region_name=region, config=_image_store_config())
    return _S3Images(_s3, os.environ["SITE_BUCKET"])


def _list_enquiries(event, table) -> dict[str, object]:  # noqa: ANN001 - injected fake in tests
    if not _is_admin(event):
        return _json(401, {"message": LIST_UNAUTHORISED})
    parameters = event.get("queryStringParameters") or {}
    try:
        cursor = enquiry_cursor(parameters.get("cursor"))
    except EnquiryRejected as error:
        return _json(400, {"message": error.message})
    try:
        result = _query_enquiries(table, cursor)
    except ClientError as error:
        print(f"enquiry list failed code={_error_code(error)}")
        return _json(500, {"message": LIST_FAILED})

    rows = []
    for raw in result.get("Items", []):
        item = _string_item(raw)
        if not all(item.get(key) for key in ("created_at", "name", "email")):
            continue
        rows.append(describe_enquiry(item))
    last = result.get("LastEvaluatedKey") or {}
    nxt = last.get("sk", {}).get("S", "") if isinstance(last.get("sk"), dict) else ""
    return _json(200, {"enquiries": rows, "more": bool(nxt), "next": nxt})


def _update_enquiry(event, table, now) -> dict[str, object]:  # noqa: ANN001 - injected fakes in tests
    if not _is_admin(event):
        return _json(401, {"message": LIST_UNAUTHORISED})
    raw = _raw_body(event)
    if len(raw.encode("utf-8")) > MAX_BODY_BYTES:
        return _json(413, {"message": TOO_LARGE_MESSAGE})
    try:
        change = accept_update(raw)
    except EnquiryRejected as error:
        return _json(400, {"message": error.message})
    try:
        current = _get_enquiry(change["id"], table)
    except ClientError as error:
        print(f"enquiry update failed code={_error_code(error)}")
        return _json(500, {"message": UPDATE_FAILED})
    if current is None:
        return _json(400, {"message": UPDATE_MISSING})
    try:
        stored = next_enquiry_state(current, change, now=now)
    except EnquiryRejected as error:
        return _json(400, {"message": error.message})
    try:
        _write_enquiry_state(change["id"], stored, table)
    except ClientError as error:
        if _error_code(error) == "ConditionalCheckFailedException":
            return _json(400, {"message": UPDATE_MISSING})
        print(f"enquiry update failed code={_error_code(error)}")
        return _json(500, {"message": UPDATE_FAILED})
    return _json(200, {"ok": True})


def _get_enquiry(enquiry_id: str, table) -> dict[str, str] | None:  # noqa: ANN001 - injected fake
    client = table if table is not None else _dynamodb_client()
    result = client.get_item(
        TableName=os.environ["ENQUIRY_TABLE"],
        Key={"pk": {"S": "ENQUIRY"}, "sk": {"S": enquiry_id}},
    )
    raw = result.get("Item")
    if not raw:
        return None
    item = _string_item(raw)
    if not all(item.get(key) for key in ("created_at", "name", "email")):
        return None
    return item


def _write_enquiry_state(enquiry_id: str, stored: dict[str, str], table) -> None:  # noqa: ANN001
    client = table if table is not None else _dynamodb_client()
    client.update_item(
        TableName=os.environ["ENQUIRY_TABLE"],
        Key={"pk": {"S": "ENQUIRY"}, "sk": {"S": enquiry_id}},
        UpdateExpression="SET #status = :status, #comments = :comments",
        ExpressionAttributeNames={"#status": "status", "#comments": "comments"},
        ExpressionAttributeValues={
            ":status": {"S": stored["status"]},
            ":comments": {"S": stored["comments"]},
        },
        ConditionExpression="attribute_exists(pk)",
    )


def _query_enquiries(table, cursor: str):  # noqa: ANN001 - injected fake in tests
    client = table if table is not None else _dynamodb_client()
    arguments = {
        "TableName": os.environ["ENQUIRY_TABLE"],
        "KeyConditionExpression": "pk = :pk",
        "ExpressionAttributeValues": {":pk": {"S": "ENQUIRY"}},
        "ScanIndexForward": False,
        "Limit": LIST_LIMIT,
    }
    if cursor:
        arguments["ExclusiveStartKey"] = {"pk": {"S": "ENQUIRY"}, "sk": {"S": cursor}}
    return client.query(**arguments)


def _is_admin(event) -> bool:
    authorizer = (event.get("requestContext") or {}).get("authorizer") or {}
    claims = (authorizer.get("jwt") or {}).get("claims") or {}
    if not isinstance(claims, dict):
        return False
    groups = claims.get("cognito:groups", "")
    if isinstance(groups, list):
        names = [str(group) for group in groups]
    else:
        text = str(groups).replace("[", " ").replace("]", " ").replace('"', " ").replace(",", " ")
        names = text.split()
    return "admin" in names


def _method(event) -> str:
    http = (event.get("requestContext") or {}).get("http") or {}
    return str(http.get("method") or "POST").upper()


def _path(event) -> str:
    http = (event.get("requestContext") or {}).get("http") or {}
    return str(http.get("path") or event.get("rawPath") or "")


def _raw_body(event) -> str:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8", errors="replace")
    if isinstance(raw, bytes):
        return raw.decode("utf-8", errors="replace")
    return str(raw)


def _string_item(raw: dict) -> dict[str, str]:
    return {
        key: value["S"]
        for key, value in raw.items()
        if isinstance(value, dict) and isinstance(value.get("S"), str)
    }


def _put_enquiry(enquiry: dict[str, str], table) -> None:
    client = table if table is not None else _dynamodb_client()
    client.put_item(
        TableName=os.environ["ENQUIRY_TABLE"],
        Item={key: {"S": value} for key, value in enquiry.items()},
    )


def _send_alert(enquiry: dict[str, str], mailer) -> None:
    addresses = _alert_addresses()
    if not addresses:
        return
    source = addresses[0]
    client = mailer if mailer is not None else _ses_client()
    for address in addresses:
        try:
            client.send_email(
                Source=source,
                Destination={"ToAddresses": [address]},
                Message={
                    "Subject": {"Data": "New Codified brief", "Charset": "UTF-8"},
                    "Body": {"Text": {"Data": alert_text(enquiry), "Charset": "UTF-8"}},
                },
            )
        except ClientError as error:
            print(f"enquiry alert failed code={_error_code(error)}")


def _alert_addresses() -> list[str]:
    raw = os.environ.get("NOTIFY_EMAIL", "")
    return [part.strip() for part in raw.split(",") if part.strip()]


def _dynamodb_client():
    global _dynamodb
    if _dynamodb is None:
        import boto3

        _dynamodb = boto3.client("dynamodb")
    return _dynamodb


def _ses_client():
    global _ses
    if _ses is None:
        import boto3

        _ses = boto3.client("ses")
    return _ses


def _json(status: int, payload: dict[str, object]) -> dict[str, object]:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json; charset=utf-8"},
        "body": json.dumps(payload),
    }


def _public_json(status: int, payload: dict[str, object]) -> dict[str, object]:
    response = _json(status, payload)
    response["headers"]["cache-control"] = "public, max-age=60"
    return response


def _attach_incoming_image(images, payload: dict, record: dict) -> None:  # noqa: ANN001
    if "image_key" not in payload:
        return
    if "image" in payload or "image_bytes" in record:
        raise PostRejected("Send the picture once.")
    claimed = _claimed_incoming(images, payload.get("image_key"))
    record["image_bytes"] = claimed["data"]
    record["image_type"] = claimed["content_type"]
    record["image_ext"] = claimed["extension"]
    record["incoming_key"] = claimed["incoming_key"]


def _attach_incoming_snaps(images, payload: dict, target: dict) -> None:  # noqa: ANN001
    if "image_keys" not in payload:
        return
    if payload.get("images"):
        raise PostRejected("Send the pictures once.")
    raw_keys = payload.get("image_keys")
    if not isinstance(raw_keys, list) or len(raw_keys) > 8:
        raise PostRejected("Use up to 8 pictures.")
    target["images"] = [_claimed_incoming(images, key) for key in raw_keys]


def _claimed_incoming(images, key: object) -> dict:  # noqa: ANN001
    if not isinstance(key, str):
        raise PostRejected("That picture could not be read.")
    store = images if images is not None else _s3_images()
    try:
        data = store.get(key)
    except ClientError as error:
        print(f"picture read failed code={_error_code(error)}")
        raise PostRejected("That picture could not be read.") from error
    return claim_incoming(key, data)


def _response(status: int, message: str, html: bool) -> dict[str, object]:
    if html:
        body = browser_page(message)
        content_type = "text/html; charset=utf-8"
    else:
        body = json.dumps({"ok": status < 400, "message": message})
        content_type = "application/json; charset=utf-8"
    return {
        "statusCode": status,
        "headers": {"content-type": content_type},
        "body": body,
    }


def _header(headers: dict, name: str) -> str:
    for key, value in headers.items():
        if key.lower() == name:
            return value or ""
    return ""


def _error_code(error: ClientError) -> str:
    return error.response.get("Error", {}).get("Code", "Unknown")
