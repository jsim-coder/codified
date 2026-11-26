from codified.analytics import (
    FIELDS,
    AnalyticsError,
    bucket_name,
    delivery_change,
    delivery_policy,
    destination_change,
    lifecycle,
    merge_policy,
    page_hits_sql,
    select_fields,
    source_plan,
    table_input,
    table_needs_update,
)
import json

import pytest


ALLOWED = [{"name": name, "mandatory": False} for name in [*FIELDS, "cs(Cookie)", "asn"]]
ACCOUNT = "810393088923"
BUCKET = f"codified-hits-{ACCOUNT}"
DISTRIBUTION = "E1EXAMPLE12345"
ARN = f"arn:aws:cloudfront::{ACCOUNT}:distribution/{DISTRIBUTION}"


def test_fields_cover_the_requested_hits_and_omit_cookies() -> None:
    assert select_fields(ALLOWED) == list(FIELDS)
    assert "cs(Cookie)" not in FIELDS
    assert "c-ip" in FIELDS
    assert "c-country" in FIELDS
    assert "cs(Referer)" in FIELDS
    assert "cs-uri-query" in FIELDS
    with pytest.raises(AnalyticsError):
        select_fields([{"name": "date"}])


def test_bucket_policy_is_private_to_this_delivery_and_can_be_applied_twice() -> None:
    statements = delivery_policy(BUCKET, ACCOUNT)
    assert bucket_name(ACCOUNT) == BUCKET
    resources = [item["Resource"] for item in statements]
    assert resources == [f"arn:aws:s3:::{BUCKET}/hits/*", f"arn:aws:s3:::{BUCKET}"]
    assert all(item["Principal"] == {"Service": "delivery.logs.amazonaws.com"} for item in statements)
    assert all(item["Condition"]["StringEquals"]["aws:SourceAccount"] == ACCOUNT for item in statements)
    first = merge_policy(None, statements)
    assert first is not None
    assert merge_policy(first, statements) is None
    kept = json.loads(first)
    kept["Statement"].append({"Sid": "Other", "Effect": "Deny", "Action": "s3:DeleteBucket", "Resource": "*"})
    merged = json.loads(merge_policy(json.dumps(kept), statements))
    assert [item["Sid"] for item in merged["Statement"]] == ["Other", "CodifiedHitsDelivery", "CodifiedHitsDeliveryRead"]


def test_delivery_and_table_match_on_a_second_run() -> None:
    assert destination_change(None, BUCKET) == "create"
    existing = {
        "outputFormat": "parquet",
        "deliveryDestinationConfiguration": {"destinationResourceArn": f"arn:aws:s3:::{BUCKET}/hits"},
    }
    assert destination_change(existing, BUCKET) == "present"
    with pytest.raises(AnalyticsError):
        destination_change(
            {
                "outputFormat": "json",
                "deliveryDestinationConfiguration": {"destinationResourceArn": f"arn:aws:s3:::{BUCKET}/hits"},
            },
            BUCKET,
        )
    wanted = {
        "recordFields": list(FIELDS),
        "s3DeliveryConfiguration": {
            "suffixPath": "{distributionid}/{yyyy}/{MM}/{dd}/{HH}",
            "enableHiveCompatiblePath": True,
        },
    }
    assert delivery_change(None) == "create"
    assert delivery_change(wanted) == "present"
    assert delivery_change({**wanted, "recordFields": ["date"]}) == "update"
    name, create = source_plan([], ARN)
    assert (name, create) == ("codified-hits", True)
    assert source_plan([{"name": "older", "resourceArns": [ARN], "logType": "ACCESS_LOGS"}], ARN) == ("older", False)
    with pytest.raises(AnalyticsError):
        source_plan([{"name": "codified-hits", "resourceArns": ["arn:aws:cloudfront::1:distribution/EOTHER"], "logType": "ACCESS_LOGS"}], ARN)
    table = table_input(BUCKET, DISTRIBUTION)
    assert table["StorageDescriptor"]["Location"] == f"s3://{BUCKET}/hits/"
    assert "cs(Cookie)" not in {column["Name"] for column in table["StorageDescriptor"]["Columns"]}
    assert table["Parameters"]["projection.distributionid.values"] == DISTRIBUTION
    assert table["Parameters"]["storage.location.template"].endswith(
        "distributionid=${distributionid}/year=${year}/month=${month}/day=${day}/hour=${hour}/"
    )
    assert not table_needs_update(table, table)
    assert lifecycle(90)["Rules"][0]["Expiration"] == {"Days": 90}
    query = page_hits_sql()
    assert "utm_source" in query
    assert "`cs(Referer)`" in query
    assert "`cs-uri-stem` LIKE '%.html'" in query
    assert "c-ip" not in query
