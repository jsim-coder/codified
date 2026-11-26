"""Turn one Markdown file per article into a dated post.

Add a file under content/articles. The name starts with the date, for
example 2026-11-22-a-short-note.md. The first line is the title. The next
paragraph is the standfirst, kept as plain text. The rest of the note may
use **bold**, a line starting with "* " or "- " for a bullet, and a line
starting with "1. " for a numbered item. "## " and "### " start headings.
A pipe table with a dashed separator row becomes a table.
One image, if you have one, goes in a folder of the same name as the page:
content/articles/a-short-note/figure.png.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from html import escape
from pathlib import Path

from codified.projects import SNAP_SUFFIXES, _page
from codified.prose import opening_paragraph, render_body

SITE = "https://codified.com.au"


@dataclass(frozen=True)
class Article:
    slug: str
    title: str
    published: date
    standfirst: str
    body: str
    image: Path | None


def load_article_sources(source: Path) -> list[dict]:
    """Raw notes for the article store. The body is the text after the title."""
    if not source.is_dir():
        return []
    records = []
    for path in sorted(source.glob("*.md")):
        published, slug = _date_and_slug(path)
        lines = path.read_text(encoding="utf-8").splitlines()
        if not lines or not lines[0].startswith("# "):
            raise ValueError(f"{path.name} needs a title on the first line.")
        title = lines[0][2:].strip()
        if not title:
            raise ValueError(f"{path.name} needs a title.")
        image = _one_image(path.parent / slug, path.name)
        records.append(
            {
                "slug": slug,
                "title": title,
                "body": "\n".join(lines[1:]).strip(),
                "created_at": f"{published.isoformat()}T00:00:00Z",
                "image": image,
            }
        )
    return records


def load_articles(source: Path) -> list[Article]:
    if not source.is_dir():
        return []
    articles = [_load_article(path) for path in sorted(source.glob("*.md"))]
    articles.sort(key=lambda article: (article.published, article.slug), reverse=True)
    return articles


def _load_article(path: Path) -> Article:
    published, slug = _date_and_slug(path)
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or not lines[0].startswith("# "):
        raise ValueError(f"{path.name} needs a title on the first line.")
    title = lines[0][2:].strip()
    if not title:
        raise ValueError(f"{path.name} needs a title.")
    standfirst, rest = opening_paragraph(lines[1:])
    if not standfirst:
        raise ValueError(f"{path.name} needs a standfirst.")
    return Article(
        slug=slug,
        title=title,
        published=published,
        standfirst=standfirst,
        body=render_body(rest),
        image=_one_image(path.parent / slug, path.name),
    )


def _date_and_slug(path: Path) -> tuple[date, str]:
    stem = path.stem
    if len(stem) < 12 or stem[10] != "-":
        raise ValueError(f"{path.name} needs a date, as in 2026-11-22-note.md.")
    try:
        published = datetime.strptime(stem[:10], "%Y-%m-%d").date()
    except ValueError as error:
        raise ValueError(f"{path.name} needs a real date.") from error
    slug = stem[11:]
    if not slug.replace("-", "").isalnum():
        raise ValueError(f"{path.name} needs a plain file name after the date.")
    return published, slug


def _one_image(folder: Path, label: str) -> Path | None:
    if not folder.is_dir():
        return None
    images = sorted(
        path for path in folder.iterdir() if path.is_file() and path.suffix.lower() in SNAP_SUFFIXES
    )
    if len(images) > 1:
        raise ValueError(f"{label} has more than one image. Keep a single figure.")
    return images[0] if images else None


def build_articles(source: Path, site_root: Path) -> None:
    articles = load_articles(source)
    pages = site_root / "articles"
    pages.mkdir(parents=True, exist_ok=True)
    expected_pages = {f"{article.slug}.html" for article in articles}
    expected_dirs = {article.slug for article in articles if article.image is not None}
    for stale in pages.glob("*.html"):
        if stale.name not in expected_pages:
            stale.unlink()
    for child in list(pages.iterdir()):
        if child.is_dir() and child.name not in expected_dirs:
            for stale in child.iterdir():
                if stale.is_file():
                    stale.unlink()
            child.rmdir()
    (site_root / "articles.html").write_text(_index_page(articles), encoding="utf-8", newline="\n")
    for article in articles:
        image_name = _publish_image(pages, article)
        (pages / f"{article.slug}.html").write_text(
            _article_page(article, image_name), encoding="utf-8", newline="\n"
        )


def _publish_image(pages: Path, article: Article) -> str | None:
    dest = pages / article.slug
    if article.image is None:
        return None
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / article.image.name
    target.write_bytes(article.image.read_bytes())
    for stale in dest.iterdir():
        if stale.is_file() and stale.name != article.image.name:
            stale.unlink()
    return article.image.name


def _index_page(articles: list[Article]) -> str:
    if not articles:
        main = (
            "    <p class=\"index\">Articles</p>\n"
            "    <h1>Notes will be published here.</h1>\n"
            "    <p>Articles will cover how a small practice builds, secures, and runs software on AWS. "
            "Nothing is published yet.</p>\n"
            "    <a class=\"btn\" href=\"/\">Back to Codified</a>"
        )
        description = "Notes on building and securing software on AWS. Nothing is published yet."
    else:
        rows = "\n".join(_index_row(article) for article in articles)
        main = (
            "    <p class=\"index\">Articles</p>\n"
            "    <h1>Notes</h1>\n"
            "    <p>How a small practice builds, secures, and runs software.</p>\n"
            "    <div class=\"article-list\">\n"
            f"{rows}\n"
            "    </div>"
        )
        description = "Notes on building and securing software on AWS."
    return _page(
        title="Articles — Codified",
        description=description,
        canonical=f"{SITE}/articles.html",
        main=main,
        main_class="article-index",
    )


def _index_row(article: Article) -> str:
    figure = ""
    row_class = "article-row"
    if article.image is not None:
        row_class = "article-row has-figure"
        figure = (
            "\n          <img class=\"article-thumb\" src=\"/articles/{slug}/{name}\" alt=\"\">"
        ).format(slug=escape(article.slug), name=escape(article.image.name))
    return (
        "        <a class=\"{row_class}\" href=\"/articles/{slug}.html\">{figure}\n"
        "          <div>\n"
        "            <h2>{title}</h2>\n"
        "            <time datetime=\"{iso}\">{shown}</time>\n"
        "            <p>{standfirst}</p>\n"
        "          </div>\n"
        "        </a>"
    ).format(
        row_class=row_class,
        slug=escape(article.slug),
        title=escape(article.title),
        iso=article.published.isoformat(),
        shown=escape(_shown_date(article.published)),
        standfirst=escape(article.standfirst),
        figure=figure,
    )


def _article_page(article: Article, image_name: str | None) -> str:
    figure = ""
    if image_name:
        figure = (
            "\n    <img class=\"article-figure\" src=\"/articles/{slug}/{name}\" alt=\"\">"
        ).format(slug=escape(article.slug), name=escape(image_name))
    body = f"\n    <div class=\"article-body\">\n{article.body}\n    </div>" if article.body else ""
    main = (
        "    <p class=\"index\">Article</p>\n"
        f"    <h1>{escape(article.title)}</h1>\n"
        f"    <time class=\"article-date\" datetime=\"{article.published.isoformat()}\">"
        f"{escape(_shown_date(article.published))}</time>{figure}\n"
        f"    <p class=\"standfirst\">{escape(article.standfirst)}</p>{body}\n"
        "    <a class=\"btn\" href=\"/articles.html\">All articles</a>"
    )
    return _page(
        title=f"{article.title} — Codified",
        description=article.standfirst,
        canonical=f"{SITE}/articles/{article.slug}.html",
        main=main,
        main_class="article-page",
    )


def _shown_date(published: date) -> str:
    return f"{published.day} {published.strftime('%B %Y')}"
