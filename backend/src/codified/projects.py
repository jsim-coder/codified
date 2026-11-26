"""Turn one Markdown file per project into the public cards and pages.

Add a file under content/projects. The name starts with a number so the
cards stay in order, for example 04-harbour.md. The first line is the
title. The next paragraph is the card, kept as plain text. The rest of the
page may use **bold**, a line starting with "* " or "- " for a bullet, and a
line starting with "1. " for a numbered item. "## " and "### " start headings.
A pipe table with a dashed separator row becomes a table.
Screen snaps are image files in a folder with the same name as the page, for
example content/projects/harbour/01-home.png.
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from pathlib import Path

from codified.prose import opening_paragraph, render_body

SITE = "https://codified.com.au"
SNAP_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


@dataclass(frozen=True)
class Project:
    slug: str
    title: str
    summary: str
    body: str


def load_project_sources(source: Path) -> list[dict]:
    """Raw briefs for the project store. Pictures stay in filename order."""
    if not source.is_dir():
        return []
    records = []
    for path in sorted(source.glob("*.md")):
        lines = path.read_text(encoding="utf-8").splitlines()
        if not lines or not lines[0].startswith("# "):
            raise ValueError(f"{path.name} needs a title on the first line.")
        title = lines[0][2:].strip()
        if not title:
            raise ValueError(f"{path.name} needs a title.")
        stem = path.stem
        order = 0
        slug = stem
        if len(stem) > 3 and stem[2] == "-" and stem[:2].isdigit():
            order = int(stem[:2])
            slug = stem[3:]
        if not slug.replace("-", "").isalnum():
            raise ValueError(f"{path.name} needs a plain file name.")
        folder = path.parent / slug
        images = []
        if folder.is_dir():
            images = sorted(
                item for item in folder.iterdir() if item.is_file() and item.suffix.lower() in SNAP_SUFFIXES
            )
        records.append(
            {
                "slug": slug,
                "title": title,
                "body": "\n".join(lines[1:]).strip(),
                "order": f"{order:04d}",
                "images": images,
            }
        )
    return records


def load_projects(source: Path) -> list[Project]:
    paths = sorted(source.glob("*.md"))
    if not paths:
        raise ValueError(f"No project briefs in {source}")
    return [_load_project(path) for path in paths]


def _load_project(path: Path) -> Project:
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or not lines[0].startswith("# "):
        raise ValueError(f"{path.name} needs a title on the first line.")
    title = lines[0][2:].strip()
    if not title:
        raise ValueError(f"{path.name} needs a title.")
    summary, rest = opening_paragraph(lines[1:])
    if not summary:
        raise ValueError(f"{path.name} needs a card summary.")
    slug = path.stem
    if len(slug) > 3 and slug[2] == "-" and slug[:2].isdigit():
        slug = slug[3:]
    if not slug.replace("-", "").isalnum():
        raise ValueError(f"{path.name} needs a plain file name.")
    return Project(slug=slug, title=title, summary=summary, body=render_body(rest))


def build_projects(source: Path, site_root: Path) -> None:
    projects = load_projects(source)
    pages = site_root / "projects"
    pages.mkdir(parents=True, exist_ok=True)
    expected = {f"{project.slug}.html" for project in projects}
    for stale in pages.glob("*.html"):
        if stale.name not in expected:
            stale.unlink()
    (site_root / "projects.html").write_text(_index_page(projects), encoding="utf-8", newline="\n")
    for project in projects:
        snaps = _publish_snaps(source, pages, project.slug)
        (pages / f"{project.slug}.html").write_text(
            _project_page(project, snaps), encoding="utf-8", newline="\n"
        )


def _index_page(projects: list[Project]) -> str:
    cards = "\n".join(
        "        <a class=\"project-card\" href=\"/projects/{slug}.html\">\n"
        "          <h2>{title}</h2>\n"
        "          <p>{summary}</p>\n"
        "          <span class=\"more\">Read the brief</span>\n"
        "        </a>".format(
            slug=escape(project.slug),
            title=escape(project.title),
            summary=escape(project.summary),
        )
        for project in projects
    )
    main = (
        "    <p class=\"index\">Projects</p>\n"
        "    <h1>Here are some of the projects delivered by Codified.</h1>\n"
        "    <p>Each card provides a short brief of the project.</p>\n"
        "    <div class=\"project-cards\">\n"
        f"{cards}\n"
        "    </div>"
    )
    names = [project.title for project in projects]
    if len(names) == 1:
        listed = names[0]
    else:
        listed = ", ".join(names[:-1]) + f", and {names[-1]}"
    return _page(
        title="Projects — Codified",
        description=f"Project briefs for {listed}.",
        canonical=f"{SITE}/projects.html",
        main=main,
    )


def _publish_snaps(source: Path, pages: Path, slug: str) -> list[str]:
    folder = source / slug
    images = []
    if folder.is_dir():
        images = sorted(
            path for path in folder.iterdir()
            if path.is_file() and path.suffix.lower() in SNAP_SUFFIXES
        )
    names = [path.name for path in images]
    dest = pages / slug
    if names:
        dest.mkdir(parents=True, exist_ok=True)
        for path in images:
            (dest / path.name).write_bytes(path.read_bytes())
        for stale in dest.iterdir():
            if stale.is_file() and stale.name not in names:
                stale.unlink()
    elif dest.is_dir():
        for stale in list(dest.iterdir()):
            if stale.is_file():
                stale.unlink()
        dest.rmdir()
    return names


def _snap_label(name: str) -> str:
    stem = Path(name).stem
    if len(stem) > 3 and stem[2] == "-" and stem[:2].isdigit():
        stem = stem[3:]
    label = stem.replace("-", " ").replace("_", " ").strip()
    return label or "Screen snap"


def _snaps(slug: str, names: list[str]) -> str:
    if names:
        frames = "\n".join(
            "        <img class=\"snap\" src=\"/projects/{slug}/{name}\" alt=\"{label}\">".format(
                slug=escape(slug),
                name=escape(name),
                label=escape(_snap_label(name)),
            )
            for name in names
        )
    else:
        frames = "\n".join("        <div class=\"snap\"></div>" for _ in range(3))
    return (
        "    <section class=\"snaps\" aria-label=\"Screen snaps\">\n"
        "      <h2>Screen snaps</h2>\n"
        "      <div class=\"snap-grid\">\n"
        f"{frames}\n"
        "      </div>\n"
        "    </section>"
    )


def _project_page(project: Project, snaps: list[str]) -> str:
    body = f"\n    <div class=\"project-body\">\n{project.body}\n    </div>" if project.body else ""
    main = (
        f"    <p class=\"index\">Project</p>\n"
        f"    <h1>{escape(project.title)}</h1>\n"
        f"    <p>{escape(project.summary)}</p>{body}\n"
        f"{_snaps(project.slug, snaps)}\n"
        "    <a class=\"btn\" href=\"/projects.html\">All projects</a>"
    )
    return _page(
        title=f"{project.title} — Codified",
        description=project.summary,
        canonical=f"{SITE}/projects/{project.slug}.html",
        main=main,
    )


def _page(title: str, description: str, canonical: str, main: str, main_class: str = "project-page") -> str:
    return f"""<!DOCTYPE html>
<html lang="en-AU">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <meta name="description" content="{escape(description)}">
  <link rel="canonical" href="{escape(canonical)}">
  <link rel="icon" href="/favicon.png" type="image/png">
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,560&amp;family=Outfit:wght@400;600&amp;display=swap">
  <link rel="stylesheet" href="/css/styles.css">
</head>
<body>
  <header class="mast">
    <div class="mast-inner">
      <a class="mark" href="/"><img src="/logo.png" alt="codified.com.au" width="390" height="68"></a>
      <nav class="nav" aria-label="Primary">
        <a href="/#creators">Creators and small business</a>
        <a href="/projects.html">Projects</a>
        <a href="/articles.html">Articles</a>
        <a class="btn" href="/#contact">Explore the Possible</a>
      </nav>
    </div>
  </header>
  <main class="sheet plain {main_class}">
{main}
  </main>
  <footer class="footer">
    <div class="footer-inner">
      <div>
        <a class="mark footer-mark" href="/"><img src="/logo.png" alt="codified.com.au" width="390" height="68"></a>
        <p class="footer-label">Codified - Strategy, Technology and Security – Australia</p>
      </div>
      <nav aria-label="Footer">
        <a href="/projects.html">Projects</a>
        <a href="/articles.html">Articles</a>
        <a href="/#contact">Contact</a>
        <a href="/admin.html">Admin</a>
      </nav>
    </div>
  </footer>
</body>
</html>
"""
