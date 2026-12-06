"""Markdown adapter: a small line parser (headings, quotes, lists, emphasis)."""

import re

from .base import Block, EmKind, ParsedChapter, ParsedDoc, clean, decode_text

HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
SETEXT = re.compile(r"^(=+|-+)\s*$")
LIST = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
CODE = re.compile(r"`([^`]*)`")
EMPH = re.compile(r"(\*\*|__)(.+?)\1|(\*|_)(?!\s)(.+?)(?<!\s)\3")
FRONT_MATTER = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)


def _inline(s: str) -> tuple[str, list[tuple[int, int, EmKind]]]:
    s = IMAGE.sub(r"\1", s)
    s = LINK.sub(r"\1", s)
    s = CODE.sub(r"\1", s)
    out, em, last = [], [], 0
    length = 0
    for m in EMPH.finditer(s):
        out.append(s[last : m.start()])
        length += m.start() - last
        inner = m.group(2) if m.group(2) is not None else m.group(4)
        kind: EmKind = "b" if m.group(1) else "i"
        em.append((length, length + len(inner), kind))
        out.append(inner)
        length += len(inner)
        last = m.end()
    out.append(s[last:])
    return "".join(out), em


def _block(kind: str, raw: str, level: int | None = None) -> Block | None:
    text, em = _inline(clean(raw))
    if not text:
        return None
    return Block(type=kind, text=text, level=level, em=em or None)  # pyright: ignore[reportArgumentType]


def parse_markdown(data: bytes, fallback_title: str) -> ParsedDoc:
    text = FRONT_MATTER.sub("", decode_text(data).replace("\r\n", "\n"))
    blocks: list[Block] = []
    para: list[str] = []
    quote: list[str] = []
    in_code = False

    def flush() -> None:
        if para:
            b = _block("p", " ".join(para))
            if b:
                blocks.append(b)
            para.clear()
        if quote:
            b = _block("quote", " ".join(quote))
            if b:
                blocks.append(b)
            quote.clear()

    for line in text.split("\n"):
        if line.strip().startswith("```"):
            flush()
            in_code = not in_code
            continue
        if in_code:
            if line.strip():
                blocks.append(Block(text=line.rstrip()))
            continue
        if not line.strip():
            flush()
            continue
        if (m := SETEXT.match(line)) and para and not quote:
            title = " ".join(para)
            para.clear()
            b = _block("h", title, 1 if m.group(1)[0] == "=" else 2)
            if b:
                blocks.append(b)
            continue
        if m := HEADING.match(line):
            flush()
            b = _block("h", m.group(2), len(m.group(1)))
            if b:
                blocks.append(b)
        elif line.lstrip().startswith(">"):
            if para:
                flush()
            quote.append(line.lstrip()[1:])
        elif LIST.match(line):
            flush()
            b = _block("p", LIST.sub("", line))
            if b:
                b.text = "• " + b.text
                b.em = [(s + 2, e + 2, k) for s, e, k in b.em] if b.em else None
                blocks.append(b)
        else:
            if quote:
                flush()
            para.append(line)
    flush()

    # h1/h2 start chapters.
    chapters: list[ParsedChapter] = []
    first_h = next((b.text for b in blocks if b.type == "h"), None)
    current = ParsedChapter(title=first_h or fallback_title, blocks=[])
    for b in blocks:
        if b.type == "h" and (b.level or 9) <= 2 and current.blocks:
            chapters.append(current)
            current = ParsedChapter(title=b.text, blocks=[])
        current.blocks.append(b)
    chapters.append(current)
    h1 = next((b.text for b in blocks if b.type == "h" and b.level == 1), None)
    return ParsedDoc(title=h1 or fallback_title, chapters=chapters, format="md")
