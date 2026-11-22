"""Rebuild frontend/src/articles.html from content/articles."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from codified.articles import build_articles  # noqa: E402

build_articles(ROOT / "content" / "articles", ROOT / "frontend" / "src")
