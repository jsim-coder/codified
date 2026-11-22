"""Rebuild frontend/src/projects.html from content/projects."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from codified.projects import build_projects  # noqa: E402

build_projects(ROOT / "content" / "projects", ROOT / "frontend" / "src")
