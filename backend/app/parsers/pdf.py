"""PDF adapter (PyMuPDF): reading-order text, header/footer stripping, de-hyphenation."""

import re
from collections import Counter
from typing import Any

from .base import (
    Block,
    ParsedChapter,
    ParsedDoc,
    ParseError,
    UnsupportedFormat,
    chapters_from_paragraphs,
    clean,
)

MARGIN_BAND = 0.08  # top/bottom fraction of the page where running headers live
MIN_CHARS_PER_PAGE = 25  # below this the PDF is treated as scanned
SENTENCE_END = re.compile(r"[.!?…:;\"'”’»)\]]$")
DIGITS = re.compile(r"\d+")


def _join_lines(lines: list[str]) -> str:
    out = ""
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if out.endswith("-") and len(out) > 1 and out[-2].isalpha() and ln[:1].islower():
            out = out[:-1] + ln  # word-\nbreak → wordbreak
        elif out:
            out += " " + ln
        else:
            out = ln
    return clean(out)


def _ocr_pages(doc) -> list[list[str]]:
    try:
        import pytesseract  # pyright: ignore[reportMissingImports]
        from PIL import Image  # pyright: ignore[reportMissingImports]
    except ImportError as e:
        raise ParseError(
            "This PDF looks scanned (no text layer) and OCR is not available. "
            "Install Tesseract + 'pytesseract' to import scanned PDFs."
        ) from e
    pages: list[list[str]] = []
    for page in doc:
        pix = page.get_pixmap(dpi=200)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        text = pytesseract.image_to_string(img)
        pages.append([_join_lines(p.split("\n")) for p in re.split(r"\n\s*\n", text) if p.strip()])
    return pages


def parse_pdf(data: bytes, fallback_title: str) -> ParsedDoc:
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf  # older PyMuPDF
        except ImportError as e:
            raise UnsupportedFormat("PDF support needs the 'pymupdf' package.") from e

    doc = pymupdf.open(stream=data, filetype="pdf")
    if doc.needs_pass:
        raise ParseError("This PDF is password-protected.")

    # Pass 1: collect lines with their vertical position.
    raw_pages: list[list[tuple[list[str], bool]]] = []  # per page: (lines, in_margin)
    margin_counts: Counter[str] = Counter()
    total_chars = 0
    for page in doc:
        h = page.rect.height or 1
        blocks: list[tuple[list[str], bool]] = []
        seen: set[str] = set()
        info: dict[str, Any] = page.get_text("dict", sort=True)  # pyright: ignore[reportAssignmentType]
        for b in info["blocks"]:
            if b.get("type") != 0:
                continue
            lines = ["".join(s["text"] for s in ln["spans"]) for ln in b["lines"]]
            lines = [ln for ln in lines if ln.strip()]
            if not lines:
                continue
            y0, y1 = b["bbox"][1], b["bbox"][3]
            in_margin = y1 < h * MARGIN_BAND or y0 > h * (1 - MARGIN_BAND)
            total_chars += sum(len(ln) for ln in lines)
            if in_margin:
                key = DIGITS.sub("#", clean(" ".join(lines)).lower())
                if key not in seen:
                    seen.add(key)
                    margin_counts[key] += 1
            blocks.append((lines, in_margin))
        raw_pages.append(blocks)

    n_pages = len(raw_pages) or 1
    if total_chars / n_pages < MIN_CHARS_PER_PAGE:
        page_paras = _ocr_pages(doc)
    else:
        repeat = max(2, n_pages // 2)
        page_paras = []
        for blocks in raw_pages:
            paras: list[str] = []
            for lines, in_margin in blocks:
                text = clean(" ".join(lines))
                key = DIGITS.sub("#", text.lower())
                if in_margin and (margin_counts[key] >= repeat or key in ("#", "- # -", "page #")):
                    continue  # running header/footer or page number
                p = _join_lines(lines)
                if p:
                    paras.append(p)
            page_paras.append(paras)

    # Merge paragraphs split across page breaks; remember each paragraph's start page.
    paragraphs: list[str] = []
    starts: list[int] = []
    for pi, paras in enumerate(page_paras):
        for j, p in enumerate(paras):
            prev = paragraphs[-1] if paragraphs else ""
            if j == 0 and prev and not SENTENCE_END.search(prev) and p[:1].islower():
                if prev.endswith("-") and prev[-2:-1].isalpha():
                    paragraphs[-1] = prev[:-1] + p
                else:
                    paragraphs[-1] = prev + " " + p
            else:
                paragraphs.append(p)
                starts.append(pi)

    # Chapters from the outline when it exists, else by "Chapter X" headings.
    toc = [(lvl, clean(t), pg - 1) for lvl, t, pg, *_ in doc.get_toc() if pg >= 1]
    chapters: list[ParsedChapter] = []
    if toc:
        top = min(lvl for lvl, _, _ in toc)
        marks = sorted({(pg, t) for lvl, t, pg in toc if lvl == top})
        if paragraphs and marks and starts[0] < marks[0][0]:
            marks.insert(0, (starts[0], "Start"))
        for k, (pg, title) in enumerate(marks):
            end = marks[k + 1][0] if k + 1 < len(marks) else 10**9
            chunk = [
                Block(text=p) for p, s in zip(paragraphs, starts, strict=True) if pg <= s < end
            ]
            if chunk:
                chapters.append(
                    ParsedChapter(title=title[:300] or f"Section {k + 1}", blocks=chunk)
                )
    if not chapters:
        chapters = chapters_from_paragraphs(paragraphs)

    meta = doc.metadata or {}
    return ParsedDoc(
        title=clean(meta.get("title") or "") or fallback_title,
        author=clean(meta.get("author") or ""),
        chapters=chapters,
        format="pdf",
    )
