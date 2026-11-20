"""Save a website enquiry.

The deployment zip contains this file and a copy of enquiries.py. Tests import
codified.enquiries when that copy is not beside this module.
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
        browser_page,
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
        browser_page,
        parse_body,
    )

_dynamodb = None


def handler(event, context):  # noqa: ANN001 - Lambda signature
    return handle(event)


def handle(event, table=None, now=None):  # noqa: ANN001 - injected fakes in tests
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
    return _response(201, SUCCESS_MESSAGE, html)


def _put_enquiry(enquiry: dict[str, str], table) -> None:
    client = table if table is not None else _dynamodb_client()
    client.put_item(
        TableName=os.environ["ENQUIRY_TABLE"],
        Item={key: {"S": value} for key, value in enquiry.items()},
    )


def _dynamodb_client():
    global _dynamodb
    if _dynamodb is None:
        import boto3

        _dynamodb = boto3.client("dynamodb")
    return _dynamodb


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
