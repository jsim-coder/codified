from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

from codified.enquiries import (
    SUCCESS_MESSAGE,
    EnquiryRejected,
    accept_enquiry,
    parse_body,
)

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend" / "lambda" / "enquiry"))

import enquiry_handler  # noqa: E402


NOW = datetime(2026, 11, 20, 1, 15, tzinfo=timezone.utc)


def _fields(**overrides: str) -> dict[str, str]:
    fields = {
        "name": "Avery Chen",
        "email": "Avery@Example.com",
        "organisation": "North Pier",
        "phone": "",
        "interest": "small-business",
        "message": "We have a site.\nWe want a booking form on AWS.",
        "company_website": "",
    }
    fields.update(overrides)
    return fields


def test_valid_enquiry_shapes_the_item() -> None:
    item = accept_enquiry(_fields(), now=NOW)
    assert item is not None
    assert item["pk"] == "ENQUIRY"
    assert item["sk"].startswith("2026-11-20T01:15:00.000000Z#")
    assert item["email"] == "avery@example.com"
    assert item["name"] == "Avery Chen"
    assert item["organisation"] == "North Pier"
    assert item["interest"] == "small-business"
    assert item["message"] == "We have a site.\nWe want a booking form on AWS."
    assert item["created_at"] == "2026-11-20T01:15:00Z"
    assert "phone" not in item
    assert "company_website" not in item
    assert "ip" not in item


def test_blank_optional_fields_are_omitted() -> None:
    item = accept_enquiry(_fields(organisation="  ", phone=""), now=NOW)
    assert item is not None
    assert "organisation" not in item
    assert "phone" not in item


def test_phone_is_stored_when_present() -> None:
    item = accept_enquiry(_fields(phone="0412 345 678"), now=NOW)
    assert item is not None
    assert item["phone"] == "0412 345 678"
    assert item["phone_digits"] == "0412345678"


def test_honeypot_is_not_stored() -> None:
    assert accept_enquiry(_fields(company_website="https://spam.example")) is None


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"name": "", "email": ""}, "Enter your name and an email address."),
        ({"email": "not-an-email"}, "Enter an email address we can reply to."),
        ({"interest": "other"}, "Choose the kind of work you need."),
        ({"message": "  "}, "Tell us what you want to build."),
        ({"name": "x" * 81}, "One of the fields is too long."),
        ({"message": "y" * 2001}, "The brief is too long."),
        ({"phone": "123"}, "Enter a phone number we can call, or leave it blank."),
        ({"name": "Avery\nChen"}, "That brief could not be read."),
    ],
)
def test_invalid_enquiries_are_rejected(overrides: dict[str, str], message: str) -> None:
    with pytest.raises(EnquiryRejected) as error:
        accept_enquiry(_fields(**overrides), now=NOW)
    assert error.value.message == message
    assert "Avery" not in error.value.message
    assert "example.com" not in error.value.message


def test_form_body_reads_the_same_fields() -> None:
    raw = "name=Avery+Chen&email=avery@example.com&interest=idea&message=Need+a+site&company_website="
    fields = parse_body(raw, "application/x-www-form-urlencoded")
    item = accept_enquiry(fields, now=NOW)
    assert item is not None
    assert item["interest"] == "idea"
    assert item["message"] == "Need a site"


class _Table:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.items: list[dict] = []

    def put_item(self, **kwargs):  # noqa: ANN003 - boto shape
        if self.fail:
            raise ClientError({"Error": {"Code": "ProvisionedThroughputExceededException"}}, "PutItem")
        self.items.append(kwargs)


def _event(body: dict[str, str]) -> dict[str, object]:
    return {"headers": {"content-type": "application/json"}, "body": json.dumps(body)}


def test_handler_stores_a_valid_enquiry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENQUIRY_TABLE", "codified-enquiries")
    table = _Table()
    response = enquiry_handler.handle(_event(_fields()), table=table, now=NOW)
    assert response["statusCode"] == 201
    payload = json.loads(response["body"])
    assert payload["ok"] is True
    assert payload["message"] == SUCCESS_MESSAGE
    assert table.items[0]["TableName"] == "codified-enquiries"
    stored = table.items[0]["Item"]
    assert stored["pk"] == {"S": "ENQUIRY"}
    assert stored["email"] == {"S": "avery@example.com"}
    assert "avery@example.com" not in response["body"] or payload["message"] == SUCCESS_MESSAGE
    assert "avery@example.com" not in payload["message"]


def test_handler_does_not_store_a_honeypot() -> None:
    table = _Table()
    body = _fields(company_website="https://spam.example")
    response = enquiry_handler.handle(_event(body), table=table, now=NOW)
    assert response["statusCode"] == 200
    assert table.items == []


def test_handler_rejects_an_invalid_enquiry() -> None:
    table = _Table()
    response = enquiry_handler.handle(_event(_fields(email="nope")), table=table, now=NOW)
    assert response["statusCode"] == 400
    assert table.items == []
    assert "nope" not in response["body"]


def test_handler_hides_a_save_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENQUIRY_TABLE", "codified-enquiries")
    response = enquiry_handler.handle(_event(_fields()), table=_Table(fail=True), now=NOW)
    assert response["statusCode"] == 500
    assert "ProvisionedThroughput" not in response["body"]
    assert "avery" not in response["body"].lower()


def test_handler_rejects_an_oversized_body() -> None:
    response = enquiry_handler.handle(
        {"headers": {"content-type": "application/json"}, "body": "x" * 12_001},
        table=_Table(),
        now=NOW,
    )
    assert response["statusCode"] == 413


def test_handler_source_does_not_log_the_brief() -> None:
    source = (REPO / "backend" / "lambda" / "enquiry" / "enquiry_handler.py").read_text(encoding="utf-8")
    assert 'print(f"enquiry save failed code=' in source
    assert "enquiry[" not in source.split("print", 1)[1]
