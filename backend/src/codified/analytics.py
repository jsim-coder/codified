"""Plan CloudFront hit logs in a private bucket, with an Athena table over them.

The script can be run again. A bucket, delivery, or table that already matches
is left as it is. Visitor addresses stay in the private log bucket. Cookies
are not recorded. Country comes from the c-country log field. City is not a
standard log field, so this setup does not add a CloudFront function.
"""

from __future__ import annotations

import json
import re

SITE_REGION = "ap-southeast-2"
LOGS_REGION = "us-east-1"
STACK_NAME = "codified-site"
SOURCE_NAME = "codified-hits"
DESTINATION_NAME = "codified-hits"
BUCKET_PREFIX = "codified-hits"
HITS_PREFIX = "hits"
RESULTS_PREFIX = "athena-results"
DATABASE = "codified_hits"
TABLE = "hits"
WORKGROUP = "codified-hits"
RETENTION_DAYS = 90
YEAR_RANGE = "2026,2036"
SUFFIX_PATH = "{distributionid}/{yyyy}/{MM}/{dd}/{HH}"
HIVE_KEYS = ("distributionid", "year", "month", "day", "hour")
FIELDS = (
    "date",
    "time",
    "c-ip",
    "cs-method",
    "cs(Host)",
    "cs-uri-stem",
    "sc-status",
    "cs(Referer)",
    "cs(User-Agent)",
    "cs-uri-query",
    "c-country",
    "x-edge-result-type",
)
DELIVERY_SID = "CodifiedHitsDelivery"
DELIVERY_READ_SID = "CodifiedHitsDeliveryRead"
_DISTRIBUTION_ID = re.compile(r"^E[A-Z0-9]+$")
_ACCOUNT = re.compile(r"^\d{12}$")
_PARQUET_INPUT = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat"
_PARQUET_OUTPUT = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat"
_PARQUET_SERDE = "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"


class AnalyticsError(RuntimeError):
    """Hit analytics cannot be set up without changing something it must not change."""


def bucket_name(account: str) -> str:
    if not _ACCOUNT.match(account):
        raise AnalyticsError("The AWS account id is not a 12 digit number.")
    return f"{BUCKET_PREFIX}-{account}"


def distribution_id(value: str) -> str:
    if not _DISTRIBUTION_ID.match(value or ""):
        raise AnalyticsError(f"{value!r} is not a CloudFront distribution id.")
    return value


def select_fields(allowed: list[dict]) -> list[str]:
    names = {field.get("name") for field in allowed}
    missing = [field for field in FIELDS if field not in names]
    if missing:
        raise AnalyticsError(
            "CloudFront access logs do not offer "
            + ", ".join(missing)
            + ". Refusing to record a different set."
        )
    if "cs(Cookie)" in FIELDS:
        raise AnalyticsError("Cookie values are not recorded.")
    return list(FIELDS)


def destination_resource_arn(bucket: str, prefix: str = HITS_PREFIX) -> str:
    return f"arn:aws:s3:::{bucket}/{prefix}"


def delivery_policy(bucket: str, account: str, prefix: str = HITS_PREFIX) -> list[dict]:
    source = f"arn:aws:logs:{LOGS_REGION}:{account}:delivery-source:*"
    condition = {
        "StringEquals": {"aws:SourceAccount": account},
        "ArnLike": {"aws:SourceArn": source},
    }
    write_condition = {
        "StringEquals": {
            "aws:SourceAccount": account,
            "s3:x-amz-acl": "bucket-owner-full-control",
        },
        "ArnLike": {"aws:SourceArn": source},
    }
    return [
        {
            "Sid": DELIVERY_SID,
            "Effect": "Allow",
            "Principal": {"Service": "delivery.logs.amazonaws.com"},
            "Action": "s3:PutObject",
            "Resource": f"arn:aws:s3:::{bucket}/{prefix}/*",
            "Condition": write_condition,
        },
        {
            "Sid": DELIVERY_READ_SID,
            "Effect": "Allow",
            "Principal": {"Service": "delivery.logs.amazonaws.com"},
            "Action": ["s3:GetBucketAcl", "s3:ListBucket"],
            "Resource": f"arn:aws:s3:::{bucket}",
            "Condition": condition,
        },
    ]


def merge_policy(existing: str | None, statements: list[dict]) -> str | None:
    document = json.loads(existing) if existing else {"Version": "2012-10-17", "Statement": []}
    current = document.get("Statement", [])
    if isinstance(current, dict):
        current = [current]
    wanted = {statement["Sid"]: statement for statement in statements}
    kept = [statement for statement in current if statement.get("Sid") not in wanted]
    merged = kept + [wanted[statement["Sid"]] for statement in statements]
    if current == merged and document.get("Version") == "2012-10-17":
        return None
    document["Version"] = "2012-10-17"
    document["Statement"] = merged
    return json.dumps(document)


def lifecycle(days: int) -> dict:
    if days < 1:
        raise AnalyticsError("Retention must be at least one day.")
    return {
        "Rules": [
            {
                "ID": "CodifiedHitsExpire",
                "Status": "Enabled",
                "Filter": {"Prefix": f"{HITS_PREFIX}/"},
                "Expiration": {"Days": days},
                "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1},
            },
            {
                "ID": "CodifiedHitsQueryResultsExpire",
                "Status": "Enabled",
                "Filter": {"Prefix": f"{RESULTS_PREFIX}/"},
                "Expiration": {"Days": days},
                "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1},
            },
        ]
    }


def source_plan(sources: list[dict], distribution_arn: str) -> tuple[str, bool]:
    """Return the delivery source name, and whether that source still needs creating."""
    matches = [source for source in sources if distribution_arn in source.get("resourceArns", [])]
    if len(matches) > 1:
        raise AnalyticsError("This distribution already has more than one log source.")
    if matches:
        source = matches[0]
        if source.get("logType") != "ACCESS_LOGS":
            raise AnalyticsError("The existing log source for this distribution is not access logs.")
        return source["name"], False
    if any(source.get("name") == SOURCE_NAME for source in sources):
        raise AnalyticsError(f"{SOURCE_NAME} is already a log source for a different distribution.")
    return SOURCE_NAME, True


def destination_change(current: dict | None, bucket: str) -> str:
    wanted = destination_resource_arn(bucket)
    if current is None:
        return "create"
    configuration = current.get("deliveryDestinationConfiguration", {})
    if configuration.get("destinationResourceArn") != wanted:
        raise AnalyticsError(
            "A delivery destination named "
            f"{DESTINATION_NAME} already points somewhere else. It was left unchanged."
        )
    if current.get("outputFormat") != "parquet":
        raise AnalyticsError(
            "The existing destination is not Parquet. Parquet is fixed when the destination is created."
        )
    return "present"


def delivery_change(current: dict | None) -> str:
    if current is None:
        return "create"
    configuration = current.get("s3DeliveryConfiguration") or {}
    same = (
        list(current.get("recordFields") or []) == list(FIELDS)
        and configuration.get("suffixPath") == SUFFIX_PATH
        and configuration.get("enableHiveCompatiblePath") is True
    )
    return "present" if same else "update"


def table_input(bucket: str, distribution: str) -> dict:
    distribution_id(distribution)
    location = f"s3://{bucket}/{HITS_PREFIX}/"
    template = (
        f"{location}"
        "distributionid=${distributionid}/year=${year}/month=${month}/day=${day}/hour=${hour}/"
    )
    parameters = {
        "classification": "parquet",
        "projection.enabled": "true",
        "projection.distributionid.type": "enum",
        "projection.distributionid.values": distribution,
        "storage.location.template": template,
        "projection.year.type": "integer",
        "projection.year.range": YEAR_RANGE,
        "projection.year.digits": "4",
        "projection.month.type": "integer",
        "projection.month.range": "1,12",
        "projection.month.digits": "2",
        "projection.day.type": "integer",
        "projection.day.range": "1,31",
        "projection.day.digits": "2",
        "projection.hour.type": "integer",
        "projection.hour.range": "0,23",
        "projection.hour.digits": "2",
    }
    return {
        "Name": TABLE,
        "TableType": "EXTERNAL_TABLE",
        "Parameters": parameters,
        "PartitionKeys": [{"Name": name, "Type": "string"} for name in HIVE_KEYS],
        "StorageDescriptor": {
            "Columns": [{"Name": name, "Type": "string"} for name in FIELDS],
            "Location": location,
            "InputFormat": _PARQUET_INPUT,
            "OutputFormat": _PARQUET_OUTPUT,
            "SerdeInfo": {"SerializationLibrary": _PARQUET_SERDE},
        },
    }


def table_needs_update(current: dict | None, wanted: dict) -> bool:
    if current is None:
        return True
    stored = current.get("StorageDescriptor", {})
    wanted_stored = wanted["StorageDescriptor"]
    if stored.get("Location") != wanted_stored["Location"]:
        return True
    if _pairs(stored.get("Columns")) != _pairs(wanted_stored["Columns"]):
        return True
    if _pairs(current.get("PartitionKeys")) != _pairs(wanted["PartitionKeys"]):
        return True
    parameters = current.get("Parameters") or {}
    return any(parameters.get(key) != value for key, value in wanted["Parameters"].items())


def page_hits_sql() -> str:
    return (
        "SELECT\n"
        "  COALESCE(NULLIF(regexp_extract(`cs-uri-query`, '(?:^|&)utm_source=([^&]*)', 1), ''), '(none)') AS utm_source,\n"
        "  COALESCE(NULLIF(`cs(Referer)`, '-'), '(none)') AS referer,\n"
        "  `c-country` AS country,\n"
        "  COUNT(*) AS hits\n"
        f"FROM {DATABASE}.{TABLE}\n"
        "WHERE `cs-uri-stem` LIKE '%.html'\n"
        "   OR `cs-uri-stem` = '/'\n"
        "GROUP BY 1, 2, 3\n"
        "ORDER BY hits DESC"
    )


def _pairs(columns: list[dict] | None) -> list[tuple[str, str]]:
    return [(column["Name"], column["Type"]) for column in columns or []]
