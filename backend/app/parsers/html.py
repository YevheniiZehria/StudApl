"""HTML / XHTML → blocks. Also used by the EPUB adapter for each spine document."""

import re
import warnings

from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning
from bs4.element import NavigableString

from .base import Block, EmKind, ParsedChapter, ParsedDoc, clean, decode_text, lang_code

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

BLOCK_TAGS = ["p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre", "dd", "dt", "div"]
LEAF_TAGS = [t for t in BLOCK_TAGS if t != "div"]
STRIP_TAGS = ["script", "style", "nav", "header", "footer", "aside", "form", "noscript", "svg"]
EM_TAGS: dict[str, EmKind] = {"em": "i", "i": "i", "cite": "i", "strong": "b", "b": "b"}
_WS = re.compile(r"\s+")


def _inline(el: Tag) -> tuple[str, list[tuple[int, int, EmKind]]]:
    """Text of `el` with collapsed whitespace and emphasis ranges."""
    parts: list[str] = []
    em: list[tuple[int, int, EmKind]] = []
    length = 0

    def walk(node: Tag | NavigableString, kind: EmKind | None) -> None:
        nonlocal length
        if isinstance(node, NavigableString):
            s = _WS.sub(" ", str(node))
            if not s:
                return
            if s.startswith(" ") and (not parts or parts[-1].endswith(" ") or length == 0):
                s = s[1:]
            if s:
                parts.append(s)
                length += len(s)
            return
        if node.name == "br":
            if parts and not parts[-1].endswith(" "):
                parts.append(" ")
                length += 1
            return
        k = EM_TAGS.get(node.name or "", kind) if kind is None else kind
        start = length
        for child in node.children:
            if isinstance(child, NavigableString | Tag):
                walk(child, k)
        if k and kind is None and length > start:
            em.append((start, length, k))

    for child in el.children:
        if isinstance(child, NavigableString | Tag):
            walk(child, None)
    text = "".join(parts)
    stripped = text.rstrip()
    # Trim ranges to the final (right-stripped) text, dropping whitespace-only ones.
    out: list[tuple[int, int, EmKind]] = []
    for s, e, k in em:
        e = min(e, len(stripped))
        while s < e and stripped[s] == " ":
            s += 1
        while e > s and stripped[e - 1] == " ":
            e -= 1
        if e > s:
            out.append((s, e, k))
    return stripped, out


def _block(el: Tag) -> Block | None:
    text, em = _inline(el)
    if not text:
        return None
    name = el.name or "p"
    if name[0] == "h" and name[1:].isdigit():
        return Block(type="h", text=text, level=int(name[1:]), em=em or None)
    if name == "blockquote" or el.find_parent("blockquote"):
        return Block(type="quote", text=text, em=em or None)
    if name == "li":
        text = "• " + text
        shifted: list[tuple[int, int, EmKind]] = [(s + 2, e + 2, k) for s, e, k in em]
        return Block(type="p", text=text, em=shifted or None)
    return Block(type="p", text=text, em=em or None)


def html_blocks(html: str | bytes) -> tuple[str | None, list[Block], BeautifulSoup]:
    soup = BeautifulSoup(html, "lxml")
    for t in soup(STRIP_TAGS):
        t.decompose()
    body = soup.find("article") or soup.find("main") or soup.body or soup
    blocks: list[Block] = []
    for el in body.find_all(BLOCK_TAGS):  # pyright: ignore[reportAttributeAccessIssue]
        if not isinstance(el, Tag) or el.find(BLOCK_TAGS):
            continue  # containers: their block children are visited themselves
        b = _block(el)
        if b:
            blocks.append(b)
    if not blocks:
        text = body.get_text("\n")
        blocks = [Block(text=clean(x)) for x in text.split("\n") if clean(x)]
    title = next((b.text for b in blocks if b.type == "h"), None)
    return title, blocks, soup


def parse_html(data: bytes, fallback_title: str) -> ParsedDoc:
    html = decode_text(data)
    title, blocks, soup = html_blocks(html)
    doc_title = clean(soup.title.get_text()) if soup.title else ""
    meta_author = soup.find("meta", attrs={"name": "author"})
    author = str(meta_author.get("content", "")) if isinstance(meta_author, Tag) else ""
    html_tag = soup.find("html")
    lang = lang_code(str(html_tag.get("lang", ""))) if isinstance(html_tag, Tag) else ""

    # Split into chapters on h1/h2 headings.
    chapters: list[ParsedChapter] = []
    current = ParsedChapter(title=title or doc_title or fallback_title, blocks=[])
    for b in blocks:
        if b.type == "h" and (b.level or 9) <= 2 and current.blocks:
            chapters.append(current)
            current = ParsedChapter(title=b.text, blocks=[])
        current.blocks.append(b)
    chapters.append(current)
    return ParsedDoc(
        title=doc_title or title or fallback_title,
        author=clean(author),
        language=lang,
        chapters=chapters,
        format="html",
    )
