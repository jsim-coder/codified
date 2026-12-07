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
    COMPLETE_NOTE,
    accept_enquiry,
    accept_update,
    acknowledgement_subject,
    acknowledgement_text,
    alert_text,
    describe_enquiry,
    enquiry_cursor,
    next_enquiry_state,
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
    assert item["status"] == "open"
    assert item["comments"] == "[]"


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
        self.rows: list[dict] = []

    def put_item(self, **kwargs):  # noqa: ANN003 - boto shape
        if self.fail:
            raise ClientError({"Error": {"Code": "ProvisionedThroughputExceededException"}}, "PutItem")
        self.items.append(kwargs)

    def query(self, **kwargs):  # noqa: ANN003 - boto shape
        assert kwargs["KeyConditionExpression"] == "pk = :pk"
        assert kwargs["ScanIndexForward"] is False
        rows = sorted(self.rows, key=lambda row: row["sk"]["S"], reverse=True)
        start = kwargs.get("ExclusiveStartKey") or {}
        if start:
            cursor = start["sk"]["S"]
            rows = [row for row in rows if row["sk"]["S"] < cursor]
        page = rows[: kwargs.get("Limit", len(rows))]
        result = {"Items": page}
        if page and len(rows) > len(page):
            result["LastEvaluatedKey"] = {"pk": page[-1]["pk"], "sk": page[-1]["sk"]}
        return result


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


def test_alert_and_admin_view_use_sydney_time() -> None:
    item = accept_enquiry(_fields(), now=NOW)
    assert item is not None
    text = alert_text(item)
    assert "New website brief." in text
    assert "Name: Avery Chen" in text
    assert "Email: avery@example.com" in text
    assert "Organisation: North Pier" in text
    assert "Work: Small business" in text
    assert "We want a booking form on AWS." in text
    assert "20 Nov 2026 12:15 AEDT" in text
    described = describe_enquiry(item)
    assert described["received"] == "20 Nov 2026 12:15 AEDT"
    assert described["interest"] == "Small business"
    assert described["status"] == "open"
    assert described["comments"] == []


def test_admin_can_add_a_note_and_complete_a_brief() -> None:
    item = accept_enquiry(_fields(), now=NOW)
    assert item is not None
    change = accept_update(json.dumps({"id": item["sk"], "comment": "Called back.", "status": "complete"}))
    stored = next_enquiry_state(item, change, now=NOW)
    assert stored["status"] == "complete"
    assert "Called back." in stored["comments"]
    assert COMPLETE_NOTE in stored["comments"]
    described = describe_enquiry({**item, **stored})
    assert described["comments"][-1]["text"] == COMPLETE_NOTE
    assert described["comments"][-1]["at"] == "20 Nov 2026 12:15 AEDT"
    again = next_enquiry_state({**item, **stored}, {"status": "complete"}, now=NOW)
    assert again["comments"].count(COMPLETE_NOTE) == 1
    with pytest.raises(EnquiryRejected) as error:
        accept_update(json.dumps({"id": "not-an-id", "status": "complete"}))
    assert error.value.message == "That brief was not found."


class _Mailer:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[dict] = []

    def send_email(self, **kwargs):  # noqa: ANN003 - boto shape
        if self.fail:
            raise ClientError({"Error": {"Code": "MessageRejected"}}, "SendEmail")
        self.calls.append(kwargs)


def test_handler_emails_the_configured_inbox(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENQUIRY_TABLE", "codified-enquiries")
    monkeypatch.setenv("NOTIFY_EMAIL", "James.Renouf@gmail.com")
    table = _Table()
    mailer = _Mailer()
    response = enquiry_handler.handle(_event(_fields()), table=table, mailer=mailer, now=NOW)
    assert response["statusCode"] == 201
    assert mailer.calls[0]["Source"] == "James.Renouf@gmail.com"
    assert mailer.calls[0]["Destination"]["ToAddresses"] == ["James.Renouf@gmail.com"]
    assert mailer.calls[0]["Message"]["Subject"]["Data"] == "New Codified brief"
    assert len(mailer.calls) == 1
    assert all("avery@example.com" not in call["Destination"]["ToAddresses"] for call in mailer.calls)
    assert "avery@example.com" not in response["body"] or json.loads(response["body"])["message"] == SUCCESS_MESSAGE


def test_handler_still_saves_when_the_alert_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENQUIRY_TABLE", "codified-enquiries")
    monkeypatch.setenv("NOTIFY_EMAIL", "James.Renouf@gmail.com")
    table = _Table()
    response = enquiry_handler.handle(_event(_fields()), table=table, mailer=_Mailer(fail=True), now=NOW)
    assert response["statusCode"] == 201
    assert table.items


def test_acknowledgement_comes_from_the_template() -> None:
    template = (REPO / "backend" / "src" / "codified" / "acknowledgement.txt").read_text(encoding="utf-8")
    assert "\nWe have your brief\n" in template
    assert "{name}" in template
    visitor = {"name": "Avery {Chen}", "email": "avery@example.com"}
    assert acknowledgement_subject(visitor) == "We have your brief"
    text = acknowledgement_text(visitor)
    assert text.startswith("Thanks Avery {Chen}.")
    assert text.endswith("\n")


def test_the_brief_list_pages_after_one_hundred(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENQUIRY_TABLE", "codified-enquiries")
    table = _Table()
    table.rows = [
        {
            "pk": {"S": "ENQUIRY"},
            "sk": {"S": f"2026-11-20T01:{index // 60:02d}:{index % 60:02d}.000000Z#{index:032x}"},
            "created_at": {"S": "2026-11-20T01:00:00Z"},
            "name": {"S": "Avery"},
            "email": {"S": "avery@example.com"},
        }
        for index in range(101)
    ]
    event = {
        "requestContext": {
            "http": {"method": "GET", "path": "/api/enquiries"},
            "authorizer": {"jwt": {"claims": {"cognito:groups": "admin"}}},
        }
    }
    first = enquiry_handler.handle(event, table=table)
    assert first["statusCode"] == 200
    page = json.loads(first["body"])
    assert len(page["enquiries"]) == 100
    assert page["more"] is True
    assert enquiry_cursor(page["next"]) == page["next"]
    event["queryStringParameters"] = {"cursor": page["next"]}
    second = enquiry_handler.handle(event, table=table)
    assert len(json.loads(second["body"])["enquiries"]) == 1
    event["queryStringParameters"] = {"cursor": "not-a-brief"}
    refused = enquiry_handler.handle(event, table=table)
    assert refused["statusCode"] == 400


def test_honeypot_does_not_send_an_alert(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NOTIFY_EMAIL", "James.Renouf@gmail.com")
    mailer = _Mailer()
    response = enquiry_handler.handle(
        _event(_fields(company_website="https://spam.example")),
        table=_Table(),
        mailer=mailer,
        now=NOW,
    )
    assert response["statusCode"] == 200
    assert mailer.calls == []


def _admin_event(method: str, path: str, body: str = "") -> dict[str, object]:
    return {
        "headers": {"content-type": "application/json"},
        "body": body,
        "requestContext": {
            "http": {"method": method, "path": path},
            "authorizer": {"jwt": {"claims": {"cognito:groups": "admin"}}},
        },
    }


def test_list_requires_an_admin_and_returns_briefs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENQUIRY_TABLE", "codified-enquiries")
    item = accept_enquiry(_fields(), now=NOW)
    assert item is not None
    table = _Table()
    table.rows = [{key: {"S": value} for key, value in item.items()}]
    denied = enquiry_handler.handle({"requestContext": {"http": {"method": "GET", "path": "/api/enquiries"}}}, table=table)
    assert denied["statusCode"] == 401
    listed = enquiry_handler.handle(_admin_event("GET", "/api/enquiries"), table=table)
    assert listed["statusCode"] == 200
    payload = json.loads(listed["body"])
    assert payload["enquiries"][0]["email"] == "avery@example.com"
    assert payload["enquiries"][0]["interest"] == "Small business"
