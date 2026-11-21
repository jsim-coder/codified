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
        acknowledgement_subject,
        acknowledgement_text,
        alert_text,
        visitor_address,
        browser_page,
        describe_enquiry,
        next_enquiry_state,
        parse_body,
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
        acknowledgement_subject,
        acknowledgement_text,
        alert_text,
        visitor_address,
        browser_page,
        describe_enquiry,
        next_enquiry_state,
        parse_body,
    )

LIST_LIMIT = 100
LIST_UNAUTHORISED = "Sign in as an admin to view briefs."
LIST_FAILED = "The brief list could not be loaded."
UPDATE_FAILED = "That brief could not be updated."
UPDATE_MISSING = "That brief was not found."

_dynamodb = None
_ses = None


def handler(event, context):  # noqa: ANN001 - Lambda signature
    return handle(event)


def handle(event, table=None, mailer=None, now=None):  # noqa: ANN001 - injected fakes in tests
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


def _list_enquiries(event, table) -> dict[str, object]:  # noqa: ANN001 - injected fake in tests
    if not _is_admin(event):
        return _json(401, {"message": LIST_UNAUTHORISED})
    try:
        result = _query_enquiries(table)
    except ClientError as error:
        print(f"enquiry list failed code={_error_code(error)}")
        return _json(500, {"message": LIST_FAILED})

    rows = []
    for raw in result.get("Items", []):
        item = _string_item(raw)
        if not all(item.get(key) for key in ("created_at", "name", "email")):
            continue
        rows.append(describe_enquiry(item))
    return _json(200, {"enquiries": rows, "more": "LastEvaluatedKey" in result})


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


def _query_enquiries(table):  # noqa: ANN001 - injected fake in tests
    client = table if table is not None else _dynamodb_client()
    return client.query(
        TableName=os.environ["ENQUIRY_TABLE"],
        KeyConditionExpression="pk = :pk",
        ExpressionAttributeValues={":pk": {"S": "ENQUIRY"}},
        ScanIndexForward=False,
        Limit=LIST_LIMIT,
    )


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
    _send_acknowledgement(enquiry, source, client)


def _send_acknowledgement(enquiry: dict[str, str], source: str, client) -> None:  # noqa: ANN001
    try:
        client.send_email(
            Source=source,
            Destination={"ToAddresses": [visitor_address(enquiry)]},
            Message={
                "Subject": {"Data": acknowledgement_subject(enquiry), "Charset": "UTF-8"},
                "Body": {"Text": {"Data": acknowledgement_text(enquiry), "Charset": "UTF-8"}},
            },
        )
    except ClientError as error:
        print(f"enquiry acknowledgement failed code={_error_code(error)}")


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
