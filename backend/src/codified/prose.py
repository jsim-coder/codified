"""Render the small set of marks used in articles and project briefs.

The opening paragraph stays plain text. After that, **bold** becomes strong
text, a line starting with "* " or "- " becomes a bullet, and a line starting
with "1. " becomes a numbered item. "## " and "### " start headings. Raw HTML
is escaped.
"""

from __future__ import annotations

from html import escape
import re

_HEADING = re.compile(r"^(#{2,3})\s+(\S.*)$")
_BULLET = re.compile(r"^[*+-]\s+")
_NUMBER = re.compile(r"^\d+\.\s+")
_BOLD = re.compile(r"\*\*(.+?)\*\*")


def opening_paragraph(lines: list[str]) -> tuple[str, list[str]]:
    index = 0
    while index < len(lines) and not lines[index].strip():
        index += 1
    paragraph: list[str] = []
    while index < len(lines) and lines[index].strip():
        paragraph.append(lines[index].strip())
        index += 1
    return " ".join(paragraph), lines[index:]


def render_body(lines: list[str]) -> str:
    blocks: list[str] = []
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped:
            index += 1
            continue
        heading = _HEADING.match(stripped)
        if heading:
            level = len(heading.group(1))
            blocks.append(f"      <h{level}>{_inline(heading.group(2).strip())}</h{level}>")
            index += 1
            continue
        if stripped == "---":
            blocks.append("      <hr>")
            index += 1
            continue
        if _BULLET.match(stripped):
            items, index = _list_items(lines, index, _BULLET)
            blocks.append(f"      <ul>\n{items}\n      </ul>")
            continue
        if _NUMBER.match(stripped):
            items, index = _list_items(lines, index, _NUMBER)
            blocks.append(f"      <ol>\n{items}\n      </ol>")
            continue
        paragraph: list[str] = []
        while index < len(lines) and lines[index].strip() and not _structural(lines[index]):
            paragraph.append(lines[index].strip())
            index += 1
        blocks.append(f"      <p>{_inline(' '.join(paragraph))}</p>")
    return "\n".join(blocks)


def _inline(text: str) -> str:
    safe = escape(text)
    return _BOLD.sub(lambda match: f"<strong>{match.group(1)}</strong>", safe)


def _structural(line: str) -> bool:
    stripped = line.strip()
    return bool(
        _HEADING.match(stripped)
        or _BULLET.match(stripped)
        or _NUMBER.match(stripped)
        or stripped == "---"
    )


def _list_items(lines: list[str], index: int, pattern: re.Pattern[str]) -> tuple[str, int]:
    items: list[str] = []
    while index < len(lines) and pattern.match(lines[index].strip()):
        text = pattern.sub("", lines[index].strip(), count=1)
        items.append(f"        <li>{_inline(text)}</li>")
        index += 1
    return "\n".join(items), index
