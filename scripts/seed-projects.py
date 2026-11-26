"""Copy content/projects into the content table when that slug is not there yet.

Safe to run again. A project an admin has already saved is left as it is,
including its pictures. Deploy calls this after the site files are published.

    SITE_BUCKET=codified-site-123 ARTICLE_TABLE=codified-articles python scripts/seed-projects.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from codified.projects import load_project_sources  # noqa: E402

REGION = "ap-southeast-2"
TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def main() -> int:
    bucket = os.environ.get("SITE_BUCKET", "")
    table = os.environ.get("ARTICLE_TABLE", "codified-articles")
    if not bucket:
        print("SITE_BUCKET is required.", file=sys.stderr)
        return 2
    for record in load_project_sources(ROOT / "content" / "projects"):
        if _exists(table, record["slug"]):
            print(f"{record['slug']}: present")
            continue
        keys = []
        for index, image in enumerate(record["images"], start=1):
            suffix = image.suffix.lower()
            stored = ".jpg" if suffix == ".jpeg" else suffix
            key = f"media/projects/{record['slug']}/{index:02d}{stored}"
            subprocess.run(
                [
                    "aws", "s3", "cp", str(image), f"s3://{bucket}/{key}",
                    "--region", REGION,
                    "--content-type", TYPES.get(suffix, "application/octet-stream"),
                    "--only-show-errors",
                ],
                check=True,
            )
            keys.append(key)
        _put(table, record, keys)
        print(f"{record['slug']}: created")
    return 0


def _exists(table: str, slug: str) -> bool:
    result = subprocess.run(
        [
            "aws", "dynamodb", "query",
            "--region", REGION,
            "--table-name", table,
            "--index-name", "by-slug",
            "--key-condition-expression", "slug = :slug",
            "--expression-attribute-values", json.dumps({":slug": {"S": slug}}),
            "--select", "COUNT",
            "--output", "json",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return int(json.loads(result.stdout).get("Count", 0)) > 0


def _put(table: str, record: dict, keys: list[str]) -> None:
    item = {
        "pk": {"S": "PROJECT"},
        "sk": {"S": f"{record['order']}#{record['slug']}"},
        "slug": {"S": record["slug"]},
        "title": {"S": record["title"]},
        "body": {"S": record["body"]},
        "created_at": {"S": ""},
        "images": {"S": json.dumps(keys)},
    }
    handle, name = tempfile.mkstemp(suffix=".json")
    os.close(handle)
    path = Path(name)
    path.write_text(json.dumps(item), encoding="utf-8")
    try:
        subprocess.run(
            [
                "aws", "dynamodb", "put-item",
                "--region", REGION,
                "--table-name", table,
                "--item", "file://" + path.resolve().as_posix(),
            ],
            check=True,
        )
    finally:
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
