"""Render the small set of marks used in articles and project briefs.

The opening paragraph stays plain text. After that, **bold** becomes strong
text, a line starting with "* " or "- " becomes a bullet, and a line starting
with "1. " becomes a numbered item. "## " and "### " start headings. A block
of pipe rows with a dashed separator becomes a table. Raw HTML is escaped.
"""

from __future__ import annotations

from html import escape
import re

_HEADING = re.compile(r"^(#{2,3})\s+(\S.*)$")
_BULLET = re.compile(r"^[*+-]\s+")
_NUMBER = re.compile(r"^\d+\.\s+")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_DELIMITER_CELL = re.compile(r"^:?-+:?$")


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
        if _starts_table(lines, index):
            table, index = _render_table(lines, index)
            blocks.append(table)
            continue
        paragraph: list[str] = []
        while index < len(lines) and lines[index].strip() and not _structural(lines[index]) and not _starts_table(lines, index):
            paragraph.append(lines[index].strip())
            index += 1
        blocks.append(f"      <p>{_inline(' '.join(paragraph))}</p>")
    return "\n".join(blocks)


def document_blocks(lines: list[str]) -> list[dict]:
    """The same marks as render_body, as data the browser can show with textContent."""
    blocks: list[dict] = []
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped:
            index += 1
            continue
        heading = _HEADING.match(stripped)
        if heading:
            level = len(heading.group(1))
            blocks.append({"type": f"h{level}", "inlines": inline_runs(heading.group(2).strip())})
            index += 1
            continue
        if stripped == "---":
            blocks.append({"type": "hr"})
            index += 1
            continue
        if _BULLET.match(stripped):
            items, index = _run_items(lines, index, _BULLET)
            blocks.append({"type": "ul", "items": items})
            continue
        if _NUMBER.match(stripped):
            items, index = _run_items(lines, index, _NUMBER)
            blocks.append({"type": "ol", "items": items})
            continue
        if _starts_table(lines, index):
            table, index = _table_block(lines, index)
            blocks.append(table)
            continue
        paragraph: list[str] = []
        while index < len(lines) and lines[index].strip() and not _structural(lines[index]) and not _starts_table(lines, index):
            paragraph.append(lines[index].strip())
            index += 1
        blocks.append({"type": "p", "inlines": inline_runs(" ".join(paragraph))})
    return blocks


def inline_runs(text: str) -> list[dict[str, str | bool]]:
    runs: list[dict[str, str | bool]] = []
    position = 0
    for match in _BOLD.finditer(text):
        if match.start() > position:
            runs.append({"text": text[position:match.start()]})
        if match.group(1):
            runs.append({"text": match.group(1), "bold": True})
        position = match.end()
    if position < len(text):
        runs.append({"text": text[position:]})
    return runs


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


def _split_row(line: str) -> list[str] | None:
    stripped = line.strip()
    if "|" not in stripped:
        return None
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|") and not stripped.endswith("\\|"):
        stripped = stripped[:-1]
    cells = [cell.strip().replace("\x00", "|") for cell in stripped.replace("\\|", "\x00").split("|")]
    return cells


def _alignments(line: str, columns: int) -> list[str] | None:
    cells = _split_row(line)
    if cells is None or len(cells) != columns:
        return None
    alignments: list[str] = []
    for cell in cells:
        compact = cell.replace(" ", "")
        if not _DELIMITER_CELL.match(compact):
            return None
        if compact.startswith(":") and compact.endswith(":"):
            alignments.append("center")
        elif compact.endswith(":"):
            alignments.append("right")
        else:
            alignments.append("")
    return alignments


def _starts_table(lines: list[str], index: int) -> bool:
    if index + 1 >= len(lines):
        return False
    header = _split_row(lines[index])
    if header is None or len(header) < 2:
        return False
    return _alignments(lines[index + 1], len(header)) is not None


def _cell(tag: str, text: str, align: str) -> str:
    kind = f' class="{align}"' if align else ""
    return f"<{tag}{kind}>{_inline(text)}</{tag}>"


def _render_table(lines: list[str], index: int) -> tuple[str, int]:
    header = _split_row(lines[index]) or []
    alignments = _alignments(lines[index + 1], len(header)) or []
    index += 2
    body: list[list[str]] = []
    while index < len(lines) and lines[index].strip() and not _structural(lines[index]):
        cells = _split_row(lines[index])
        if cells is None:
            break
        body.append(cells)
        index += 1
    head = "\n".join(
        f"              {_cell('th', text, alignments[cell] if cell < len(alignments) else '')}"
        for cell, text in enumerate(header)
    )
    rows = []
    for cells in body:
        padded = cells + [""] * max(0, len(header) - len(cells))
        row = "\n".join(
            f"              {_cell('td', text, alignments[cell] if cell < len(alignments) else '')}"
            for cell, text in enumerate(padded[: max(len(header), len(cells))])
        )
        rows.append(f"            <tr>\n{row}\n            </tr>")
    body_html = ""
    if rows:
        body_html = "          <tbody>\n" + "\n".join(rows) + "\n          </tbody>\n"
    table = (
        "      <div class=\"table-wrap\">\n"
        "        <table>\n"
        "          <thead>\n"
        "            <tr>\n"
        f"{head}\n"
        "            </tr>\n"
        "          </thead>\n"
        f"{body_html}"
        "        </table>\n"
        "      </div>"
    )
    return table, index


def _run_items(lines: list[str], index: int, pattern: re.Pattern[str]) -> tuple[list[list[dict]], int]:
    items: list[list[dict]] = []
    while index < len(lines) and pattern.match(lines[index].strip()):
        text = pattern.sub("", lines[index].strip(), count=1)
        items.append(inline_runs(text))
        index += 1
    return items, index


def _table_block(lines: list[str], index: int) -> tuple[dict, int]:
    header = _split_row(lines[index]) or []
    alignments = _alignments(lines[index + 1], len(header)) or []
    index += 2
    rows: list[list[list[dict]]] = []
    while index < len(lines) and lines[index].strip() and not _structural(lines[index]):
        cells = _split_row(lines[index])
        if cells is None:
            break
        padded = cells + [""] * max(0, len(header) - len(cells))
        rows.append([inline_runs(text) for text in padded[: max(len(header), len(cells))]])
        index += 1
    return {
        "type": "table",
        "align": alignments,
        "header": [inline_runs(text) for text in header],
        "rows": rows,
    }, index


def _list_items(lines: list[str], index: int, pattern: re.Pattern[str]) -> tuple[str, int]:
    items: list[str] = []
    while index < len(lines) and pattern.match(lines[index].strip()):
        text = pattern.sub("", lines[index].strip(), count=1)
        items.append(f"        <li>{_inline(text)}</li>")
        index += 1
    return "\n".join(items), index
