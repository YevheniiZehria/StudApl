"""EPUB 2 / 3 adapter (ebooklib + BeautifulSoup)."""

import tempfile
from pathlib import Path

from .base import ParsedChapter, ParsedDoc, clean, lang_code
from .html import html_blocks


def parse_epub(data: bytes, fallback_title: str) -> ParsedDoc:
    from ebooklib import ITEM_COVER, ITEM_DOCUMENT, ITEM_IMAGE, epub

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "book.epub"
        path.write_bytes(data)
        book = epub.read_epub(str(path), options={"ignore_ncx": True})

    def meta(ns: str, name: str) -> list:
        return book.get_metadata(ns, name) or []

    def dc(name: str) -> str:
        vals = meta("DC", name)
        return clean(str(vals[0][0])) if vals else ""

    # TOC titles by file name, used when a document has no heading of its own.
    toc_titles: dict[str, str] = {}

    def walk_toc(items) -> None:
        for it in items:
            if isinstance(it, tuple | list):
                walk_toc(it)
            elif getattr(it, "href", None) and getattr(it, "title", None):
                toc_titles.setdefault(it.href.split("#")[0], clean(it.title))

    walk_toc(book.toc)

    chapters: list[ParsedChapter] = []
    for idref, *_ in book.spine:
        item = book.get_item_with_id(idref)
        if item is None or item.get_type() != ITEM_DOCUMENT:
            continue
        heading, blocks, _ = html_blocks(item.get_content())
        if not blocks or sum(len(b.text.split()) for b in blocks) < 5:
            continue
        title = toc_titles.get(item.get_name()) or heading or f"Section {len(chapters) + 1}"
        chapters.append(ParsedChapter(title=title[:300], blocks=blocks))

    # Cover: EPUB3 cover item, EPUB2 <meta name="cover">, or an image named "cover".
    cover: bytes | str | None = None
    cover_name = ""
    for item in book.get_items():
        if item.get_type() == ITEM_COVER:
            cover, cover_name = item.get_content(), item.get_name()
            break
    if cover is None:
        for value, attrs in meta("OPF", "cover"):
            cid = (attrs or {}).get("content") or value
            item = book.get_item_with_id(cid) if cid else None
            if item is not None:
                cover, cover_name = item.get_content(), item.get_name()
                break
    if cover is None:
        for item in book.get_items_of_type(ITEM_IMAGE):
            if "cover" in item.get_name().lower():
                cover, cover_name = item.get_content(), item.get_name()
                break

    ext = Path(cover_name).suffix.lstrip(".").lower() or "jpg"
    return ParsedDoc(
        title=dc("title") or fallback_title,
        author=dc("creator"),
        language=lang_code(dc("language")),
        chapters=chapters,
        cover=cover.encode() if isinstance(cover, str) else cover,
        cover_ext=ext,
        format="epub",
    )
