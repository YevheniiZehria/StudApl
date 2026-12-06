"""FictionBook 2 adapter."""

import base64
import xml.etree.ElementTree as ET

from .base import Block, ParsedChapter, ParsedDoc, ParseError, clean, lang_code


def _local(tag: object) -> str:
    return tag.split("}", 1)[-1] if isinstance(tag, str) else ""


def _text(el: ET.Element) -> str:
    return clean("".join(el.itertext()))


def _root(data: bytes) -> ET.Element:
    try:
        from lxml import etree  # pyright: ignore[reportAttributeAccessIssue]

        parser = etree.XMLParser(recover=True, huge_tree=True, resolve_entities=False)
        root = etree.fromstring(data, parser)
        if root is None:
            raise ParseError("Invalid FB2 file.")
        return ET.fromstring(etree.tostring(root))
    except ImportError:
        return ET.fromstring(data)


def _find(el: ET.Element | None, *path: str) -> ET.Element | None:
    for name in path:
        if el is None:
            return None
        el = next((c for c in el if _local(c.tag) == name), None)
    return el


def _section_blocks(section: ET.Element, depth: int, out: list[Block]) -> None:
    for child in section:
        name = _local(child.tag)
        if name == "title":
            t = " ".join(_text(p) for p in child if _text(p)) or _text(child)
            if t:
                out.append(Block(type="h", text=t, level=min(depth + 1, 6)))
        elif name == "section":
            _section_blocks(child, depth + 1, out)
        elif name in ("p", "v", "subtitle", "text-author"):
            t = _text(child)
            if t:
                out.append(
                    Block(
                        type="h" if name == "subtitle" else "p",
                        text=t,
                        level=4 if name == "subtitle" else None,
                    )
                )
        elif name in ("cite", "epigraph", "poem", "stanza"):
            for p in child.iter():
                if _local(p.tag) in ("p", "v", "text-author") and _text(p):
                    out.append(Block(type="quote", text=_text(p)))
        elif name == "empty-line":
            continue


def parse_fb2(data: bytes, fallback_title: str) -> ParsedDoc:
    root = _root(data)
    info = _find(root, "description", "title-info")
    title_el = _find(info, "book-title")
    title = _text(title_el) if title_el is not None else fallback_title
    author = ""
    author_el = _find(info, "author")
    if author_el is not None:
        names = [
            _text(c)
            for c in author_el
            if _local(c.tag) in ("first-name", "middle-name", "last-name")
        ]
        author = clean(" ".join(n for n in names if n)) or _text(author_el)
    lang_el = _find(info, "lang")
    language = lang_code(_text(lang_el)) if lang_el is not None else ""

    chapters: list[ParsedChapter] = []
    for body in (c for c in root if _local(c.tag) == "body"):
        if body.get("name") == "notes":
            continue
        sections = [c for c in body if _local(c.tag) == "section"]
        if not sections:
            sections = [body]
        for sec in sections:
            blocks: list[Block] = []
            _section_blocks(sec, 1, blocks)
            if not blocks:
                continue
            heading = next((b.text for b in blocks if b.type == "h"), None)
            chapters.append(
                ParsedChapter(
                    title=(heading or f"Section {len(chapters) + 1}")[:300], blocks=blocks
                )
            )

    # Cover: <coverpage><image l:href="#id"/> → <binary id="id">base64</binary>.
    cover, ext = None, "jpg"
    image = None
    cp = _find(info, "coverpage")
    if cp is not None:
        image = next((c for c in cp.iter() if _local(c.tag) == "image"), None)
    if image is not None:
        href = next((v for k, v in image.attrib.items() if k.endswith("href")), "").lstrip("#")
        for b in (c for c in root if _local(c.tag) == "binary"):
            if b.get("id") == href and b.text:
                try:
                    cover = base64.b64decode(b.text)
                except ValueError:
                    cover = None
                ext = "png" if "png" in (b.get("content-type") or "") else "jpg"
                break

    return ParsedDoc(
        title=title or fallback_title,
        author=author,
        language=language,
        chapters=chapters,
        cover=cover,
        cover_ext=ext,
        format="fb2",
    )
