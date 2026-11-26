r"""Send CloudFront hits to a private bucket and query them with Athena.

Safe to run again. An existing delivery that already matches is left as it is.
The site distribution is not changed, so a later site deploy does not remove
the logs. Cookies are not recorded.

    .\.venv\Scripts\python.exe scripts\setup-hits.py
"""

from __future__ import annotations

import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from codified.analytics import (  # noqa: E402
    DATABASE,
    DESTINATION_NAME,
    FIELDS,
    LOGS_REGION,
    RESULTS_PREFIX,
    RETENTION_DAYS,
    SITE_REGION,
    STACK_NAME,
    SUFFIX_PATH,
    TABLE,
    WORKGROUP,
    AnalyticsError,
    bucket_name,
    delivery_change,
    delivery_policy,
    destination_change,
    destination_resource_arn,
    distribution_id,
    lifecycle,
    merge_policy,
    page_hits_sql,
    select_fields,
    source_plan,
    table_input,
    table_needs_update,
)


def main() -> int:
    try:
        import boto3
        from botocore.exceptions import ClientError
    except ImportError:
        print("boto3 is required. Run this with the project virtual environment.", file=sys.stderr)
        return 2
    try:
        retention = int(os.environ.get("CODIFIED_HITS_RETENTION_DAYS", str(RETENTION_DAYS)))
    except ValueError:
        print("CODIFIED_HITS_RETENTION_DAYS must be a whole number of days.", file=sys.stderr)
        return 1
    account = boto3.client("sts").get_caller_identity()["Account"]
    name = bucket_name(account)
    cloudformation = boto3.client("cloudformation", region_name=SITE_REGION)
    distribution = _distribution(cloudformation)
    arn = f"arn:aws:cloudfront::{account}:distribution/{distribution}"
    s3 = boto3.client("s3", region_name=SITE_REGION)
    logs = boto3.client("logs", region_name=LOGS_REGION)
    glue = boto3.client("glue", region_name=SITE_REGION)
    athena = boto3.client("athena", region_name=SITE_REGION)
    try:
        fields = select_fields(_allowed_fields(logs))
        _ensure_bucket(s3, name, account, retention)
        source = _ensure_source(logs, arn)
        destination = _ensure_destination(logs, name)
        action = _ensure_delivery(logs, source, destination)
        _ensure_workgroup(athena, name)
        _ensure_database(glue)
        _ensure_table(glue, name, distribution)
    except (AnalyticsError, ClientError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(f"Bucket: {name}")
    print(f"Delivery: {action}")
    print(f"Fields: {', '.join(fields)}")
    print(f"Table: {DATABASE}.{TABLE} in {SITE_REGION}, workgroup {WORKGROUP}")
    print("Page hits by referrer, utm_source, and country:")
    print(page_hits_sql())
    return 0


def _distribution(cloudformation) -> str:
    try:
        stack = cloudformation.describe_stacks(StackName=STACK_NAME)["Stacks"][0]
    except Exception as error:
        name = getattr(error, "response", {}).get("Error", {}).get("Code", "")
        if name in {"ValidationError", "ClientError"} or "does not exist" in str(error):
            raise AnalyticsError("Deploy the site before enabling hit analytics.") from error
        raise
    outputs = {item["OutputKey"]: item["OutputValue"] for item in stack.get("Outputs", [])}
    if "DistributionId" not in outputs:
        raise AnalyticsError("The site stack has no DistributionId output.")
    return distribution_id(outputs["DistributionId"])


def _allowed_fields(logs) -> list[dict]:
    page = logs.describe_configuration_templates(
        service="cloudfront",
        logTypes=["ACCESS_LOGS"],
        resourceTypes=["distribution"],
        deliveryDestinationTypes=["S3"],
    )
    templates = page.get("configurationTemplates", [])
    if not templates:
        raise AnalyticsError("CloudFront did not return an access log field list.")
    return templates[0].get("allowedFields", [])


def _ensure_bucket(s3, name: str, account: str, retention: int) -> None:
    try:
        s3.create_bucket(
            Bucket=name,
            CreateBucketConfiguration={"LocationConstraint": SITE_REGION},
        )
    except Exception as error:
        code = getattr(error, "response", {}).get("Error", {}).get("Code", "")
        if code not in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
            raise
        if code == "BucketAlreadyExists":
            raise AnalyticsError(f"The bucket {name} belongs to another account.") from error
    s3.put_public_access_block(
        Bucket=name,
        PublicAccessBlockConfiguration={
            "BlockPublicAcls": True,
            "IgnorePublicAcls": True,
            "BlockPublicPolicy": True,
            "RestrictPublicBuckets": True,
        },
    )
    s3.put_bucket_ownership_controls(
        Bucket=name,
        OwnershipControls={"Rules": [{"ObjectOwnership": "BucketOwnerEnforced"}]},
    )
    s3.put_bucket_encryption(
        Bucket=name,
        ServerSideEncryptionConfiguration={
            "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]
        },
    )
    s3.put_bucket_lifecycle_configuration(Bucket=name, LifecycleConfiguration=lifecycle(retention))
    try:
        existing = s3.get_bucket_policy(Bucket=name)["Policy"]
    except Exception as error:
        code = getattr(error, "response", {}).get("Error", {}).get("Code", "")
        if code != "NoSuchBucketPolicy":
            raise
        existing = None
    updated = merge_policy(existing, delivery_policy(name, account))
    if updated is not None:
        s3.put_bucket_policy(Bucket=name, Policy=updated)


def _ensure_source(logs, distribution_arn: str) -> str:
    sources = _pages(logs.get_paginator("describe_delivery_sources"), "deliverySources")
    name, create = source_plan(sources, distribution_arn)
    if create:
        logs.put_delivery_source(name=name, resourceArn=distribution_arn, logType="ACCESS_LOGS")
    return name


def _ensure_destination(logs, bucket: str) -> str:
    current = _named(logs.get_delivery_destination, name=DESTINATION_NAME, result="deliveryDestination")
    if destination_change(current, bucket) == "create":
        current = logs.put_delivery_destination(
            name=DESTINATION_NAME,
            outputFormat="parquet",
            deliveryDestinationConfiguration={"destinationResourceArn": destination_resource_arn(bucket)},
        )["deliveryDestination"]
    return current["arn"]


def _ensure_delivery(logs, source: str, destination: str) -> str:
    deliveries = _pages(
        logs.get_paginator("describe_deliveries"),
        "deliveries",
        deliverySourceNames=[source],
    )
    matches = [item for item in deliveries if item.get("deliveryDestinationType") == "S3"]
    if len(matches) > 1:
        raise AnalyticsError("This distribution already has more than one S3 log delivery.")
    current = matches[0] if matches else None
    if current is not None and current.get("deliveryDestinationArn") != destination:
        raise AnalyticsError("This distribution already delivers logs to a different destination.")
    action = delivery_change(current)
    configuration = {"suffixPath": SUFFIX_PATH, "enableHiveCompatiblePath": True}
    if action == "create":
        logs.create_delivery(
            deliverySourceName=source,
            deliveryDestinationArn=destination,
            recordFields=list(FIELDS),
            s3DeliveryConfiguration=configuration,
        )
    elif action == "update":
        logs.update_delivery_configuration(
            id=current["id"],
            recordFields=list(FIELDS),
            s3DeliveryConfiguration=configuration,
        )
    return action


def _ensure_workgroup(athena, bucket: str) -> None:
    output = f"s3://{bucket}/{RESULTS_PREFIX}/"
    configuration = {
        "ResultConfiguration": {
            "OutputLocation": output,
            "EncryptionConfiguration": {"EncryptionOption": "SSE_S3"},
        },
        "EnforceWorkGroupConfiguration": True,
        "PublishCloudWatchMetricsEnabled": False,
    }
    try:
        current = athena.get_work_group(WorkGroup=WORKGROUP)["WorkGroup"]["Configuration"]
    except Exception as error:
        code = getattr(error, "response", {}).get("Error", {}).get("Code", "")
        if code != "InvalidRequestException" or "not found" not in str(error).lower():
            raise
        athena.create_work_group(Name=WORKGROUP, Configuration=configuration, Description="Codified page hits")
        return
    location = (current.get("ResultConfiguration") or {}).get("OutputLocation")
    if location != output or not current.get("EnforceWorkGroupConfiguration"):
        athena.update_work_group(WorkGroup=WORKGROUP, ConfigurationUpdates=configuration)


def _ensure_database(glue) -> None:
    try:
        glue.get_database(Name=DATABASE)
    except Exception as error:
        code = getattr(error, "response", {}).get("Error", {}).get("Code", "")
        if code != "EntityNotFoundException":
            raise
        glue.create_database(DatabaseInput={"Name": DATABASE, "Description": "Codified page hits"})


def _ensure_table(glue, bucket: str, distribution: str) -> None:
    wanted = table_input(bucket, distribution)
    try:
        current = glue.get_table(DatabaseName=DATABASE, Name=TABLE)["Table"]
    except Exception as error:
        code = getattr(error, "response", {}).get("Error", {}).get("Code", "")
        if code != "EntityNotFoundException":
            raise
        current = None
    if table_needs_update(current, wanted):
        if current is None:
            glue.create_table(DatabaseName=DATABASE, TableInput=wanted)
        else:
            glue.update_table(DatabaseName=DATABASE, TableInput=wanted)


def _pages(paginator, key: str, **kwargs) -> list[dict]:
    items = []
    for page in paginator.paginate(**kwargs):
        items.extend(page.get(key, []))
    return items


def _named(call, result: str, **kwargs):
    try:
        return call(**kwargs)[result]
    except Exception as error:
        code = getattr(error, "response", {}).get("Error", {}).get("Code", "")
        if code == "ResourceNotFoundException":
            return None
        raise


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AnalyticsError as error:
        print(error, file=sys.stderr)
        raise SystemExit(1) from error

