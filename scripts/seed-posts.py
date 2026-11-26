"""Copy content/articles into the article table when that slug is not there yet.

Safe to run again. An article an admin has already saved is left as it is,
including its picture. Deploy calls this after the site files are published.

    SITE_BUCKET=codified-site-123 ARTICLE_TABLE=codified-articles python scripts/seed-posts.py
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

from codified.articles import load_article_sources  # noqa: E402

REGION = "ap-southeast-2"
TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def main() -> int:
    bucket = os.environ.get("SITE_BUCKET", "")
    table = os.environ.get("ARTICLE_TABLE", "codified-articles")
    if not bucket:
        print("SITE_BUCKET is required.", file=sys.stderr)
        return 2
    for record in load_article_sources(ROOT / "content" / "articles"):
        if _exists(table, record["slug"]):
            print(f"{record['slug']}: present")
            continue
        key = ""
        image = record["image"]
        if image is not None:
            suffix = image.suffix.lower()
            key = f"media/posts/{record['slug']}{suffix if suffix != '.jpeg' else '.jpg'}"
            subprocess.run(
                [
                    "aws", "s3", "cp", str(image), f"s3://{bucket}/{key}",
                    "--region", REGION,
                    "--content-type", TYPES.get(suffix, "application/octet-stream"),
                    "--only-show-errors",
                ],
                check=True,
            )
        _put(table, record, key)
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


def _put(table: str, record: dict, key: str) -> None:
    item = {
        "pk": {"S": "POST"},
        "sk": {"S": f"{record['created_at']}#{record['slug']}"},
        "slug": {"S": record["slug"]},
        "title": {"S": record["title"]},
        "body": {"S": record["body"]},
        "created_at": {"S": record["created_at"]},
        "image": {"S": key},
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
