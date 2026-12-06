"""PDF parsing: page text, sections, tables and chunks, with page provenance.

Design notes
- Every record keeps the 1-based PDF page number so any claim can be cited.
- Sections come from the PDF outline (TOC) when present; otherwise from a
  font-size heuristic (largest short lines on a page).
- Running headers/footers (lines repeated on many pages) are removed so they
  don't pollute chunks or claim extraction.
- Chunks never cross a page boundary, which keeps citations exact.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field

import pymupdf

PARSER_VERSION = "pymupdf-4"
CHUNK_MAX_CHARS = 1200
CHUNK_OVERLAP_MAX = 300  # carry the last paragraph forward if it is shorter than this
BOILERPLATE_MIN_SHARE = 0.4  # line on >= 40% of pages => header/footer
NUMERIC_RE = re.compile(r"(?<![A-Za-z])[-+]?\d[\d,]*(?:\.\d+)?%?")
WS_RE = re.compile(r"[ \t\u00a0]+")
# Running headers that vary by section, e.g. "Foreword continued", "Our approach continued"
CONTINUED_RE = re.compile(r"^[\w ,&'’/-]{1,60} continued$", re.IGNORECASE)
PAGE_NUM_RE = re.compile(r"^\d{1,4}\b|\b\d{1,4}$")
# Headers, nav bars and page footers live in these page bands (fraction of page height).
# Footnotes sit just above the bottom band and are unique per page, so they are kept.
TOP_BAND = 0.10
BOTTOM_BAND = 0.92


@dataclass
class ParsedReport:
    firm_id: str
    pages_total: int
    toc: list[tuple[int, str, int]] = field(default_factory=list)
    pages: list[dict] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)
    chunks: list[dict] = field(default_factory=list)
    section_source: str = "none"


def parse_page_range(spec: str, n_pages: int) -> range:
    """'341-440' -> range(341, 441), clipped to the document; '' -> all pages."""
    if not spec:
        return range(1, n_pages + 1)
    start, _, end = spec.partition("-")
    lo, hi = max(1, int(start)), min(n_pages, int(end or start))
    if lo > hi:
        raise ValueError(f"page_range {spec!r} is outside a {n_pages}-page document")
    return range(lo, hi + 1)


def clean_lines(text: str) -> list[str]:
    lines = [WS_RE.sub(" ", ln).strip() for ln in text.splitlines()]
    return [ln for ln in lines if ln]


def boiler_key(line: str) -> str:
    """Comparison key for header/footer detection: a page number at the start or end of the
    line is masked ("Page 4" == "Page 5"); numbers elsewhere are kept, so body sentences that
    differ only by a figure ("fell 10%" vs "fell 20%") never match."""
    return PAGE_NUM_RE.sub("#", line)


def find_boilerplate(edge_lines: list[list[str]]) -> set[str]:
    """Keys of lines that recur in the top/bottom band of many pages: headers, footers, nav bars.

    `edge_lines` holds, per page, only the lines found in the top/bottom bands, so text in the
    page body is never a candidate. See boiler_key for how lines are compared.
    """
    if len(edge_lines) < 4:
        return set()
    counts = Counter()
    for lines in edge_lines:
        counts.update({boiler_key(ln) for ln in lines if len(ln) < 120})
    threshold = BOILERPLATE_MIN_SHARE * len(edge_lines)
    return {ln for ln, c in counts.items() if c >= threshold}


def section_index(toc: list[tuple[int, str, int]]) -> list[tuple[int, str]]:
    """(page, 'Level1 > Level2 > ...') breadcrumbs ordered by page, from the outline."""
    out, stack = [], []
    for level, title, page in toc:
        title = WS_RE.sub(" ", title).strip()
        stack = stack[: level - 1] + [title]
        if page > 0:
            out.append((page, " > ".join(stack[-3:])))
    return sorted(out, key=lambda x: x[0])  # stable: keeps the deepest/latest per page last


def section_for_page(index: list[tuple[int, str]], page_no: int) -> str | None:
    current = None
    for p, crumb in index:
        if p > page_no:
            break
        current = crumb
    return current


def heading_by_font(page: pymupdf.Page, body_size: float) -> str | None:
    """Fallback: the largest short line on the page, if clearly bigger than body text."""
    best = (0.0, None)
    for b in page.get_text("dict")["blocks"]:
        for line in b.get("lines", []):
            text = "".join(s["text"] for s in line["spans"]).strip()
            size = max((s["size"] for s in line["spans"]), default=0)
            if 3 <= len(text) <= 90 and size >= body_size * 1.4 and size > best[0]:
                best = (size, text)
    return best[1]


def chunk_page(paragraphs: list[str]) -> list[str]:
    chunks, cur = [], []
    for para in paragraphs:
        if cur and sum(len(p) + 1 for p in cur) + len(para) > CHUNK_MAX_CHARS:
            chunks.append("\n".join(cur))
            cur = [cur[-1]] if len(cur[-1]) < CHUNK_OVERLAP_MAX else []
        cur.append(para)
    if cur:
        chunks.append("\n".join(cur))
    return chunks


def chunk_id(firm_id: str, page_no: int, idx: int, text: str) -> str:
    return hashlib.sha1(f"{firm_id}|{page_no}|{idx}|{text}".encode()).hexdigest()[:16]


def table_to_markdown(rows: list[list]) -> str:
    def cell(v):
        return WS_RE.sub(" ", str(v if v is not None else "")).replace("\n", " ").replace("|", "/")

    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [[cell(c) for c in r] + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
    lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(lines)


def parse_report(path: str, firm_id: str, page_range: str = "") -> ParsedReport:
    doc = pymupdf.open(path)
    rep = ParsedReport(firm_id=firm_id, pages_total=doc.page_count)
    rep.toc = [(lvl, title, page) for lvl, title, page in doc.get_toc()]
    pages = parse_page_range(page_range, doc.page_count)

    # Pass 1: raw text per page (blocks keep paragraph structure)
    flags = pymupdf.TEXT_DEHYPHENATE | pymupdf.TEXT_PRESERVE_WHITESPACE
    raw = {}  # page -> [(lines, in_edge_band)]
    for pno in pages:
        page = doc[pno - 1]
        h = page.rect.height or 1.0
        raw[pno] = [
            (clean_lines(b[4]), b[3] / h <= TOP_BAND or b[1] / h >= BOTTOM_BAND)
            for b in page.get_text("blocks", sort=True, flags=flags)
            if b[6] == 0  # type 0 = text
        ]
    boiler = find_boilerplate(
        [[ln for lines, edge in raw[p] if edge for ln in lines] for p in pages]
    )

    # Sections
    index = section_index(rep.toc)
    rep.section_source = "toc" if index else "font_heuristic"
    body_size = 10.0
    if not index:
        sizes = Counter()
        for pno in list(pages)[:20]:
            for b in doc[pno - 1].get_text("dict")["blocks"]:
                for line in b.get("lines", []):
                    for s in line["spans"]:
                        sizes[round(s["size"])] += len(s["text"])
        body_size = float(sizes.most_common(1)[0][0]) if sizes else 10.0

    # Pass 2: pages, chunks, tables
    for pno in pages:
        paragraphs = []
        for blk, edge in raw[pno]:
            kept = [
                ln
                for ln in blk
                if not (edge and boiler_key(ln) in boiler) and not CONTINUED_RE.match(ln)
            ]
            if kept:
                paragraphs.append(" ".join(kept))
        text = "\n".join(paragraphs)
        if index:
            section = section_for_page(index, pno) or "Front matter"
        else:
            section = heading_by_font(doc[pno - 1], body_size)
        rep.pages.append(
            {
                "firm_id": firm_id,
                "page_no": pno,
                "section": section,
                "text": text,
                "n_chars": len(text),
                "n_numeric_tokens": len(NUMERIC_RE.findall(text)),
            }
        )
        for i, ch in enumerate(chunk_page(paragraphs)):
            rep.chunks.append(
                {
                    "chunk_id": chunk_id(firm_id, pno, i, ch),
                    "firm_id": firm_id,
                    "page_no": pno,
                    "chunk_idx": i,
                    "section": section,
                    "text": ch,
                    "n_chars": len(ch),
                }
            )
        try:
            found = doc[pno - 1].find_tables().tables
        except Exception:
            found = []
        for t_idx, t in enumerate(found):
            # Re-read each cell with the page-text extractor: the table extractor's own
            # text mangles ligatures in some PDFs ("Efficiency" -> "Efcfi iency").
            page = doc[pno - 1]
            rows = [[page.get_textbox(c).strip() if c else "" for c in row.cells] for row in t.rows]
            if len(rows) < 2 or t.col_count < 2:
                continue  # layout boxes, not data tables
            rep.tables.append(
                {
                    "firm_id": firm_id,
                    "page_no": pno,
                    "table_idx": t_idx,
                    "n_rows": len(rows),
                    "n_cols": t.col_count,
                    "markdown": table_to_markdown(rows),
                }
            )
    return rep
