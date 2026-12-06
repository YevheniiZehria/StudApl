"""Unified internal representation shared by every format adapter."""

import re
from dataclasses import dataclass, field
from typing import Literal

from charset_normalizer import from_bytes
from pydantic import BaseModel

MAX_CHAPTER_WORDS = 6000
CHAPTER_RE = re.compile(
    r"^\s*(chapter|part|book|prologue|epilogue|chapitre|kapitel|cap[ií]tulo|capitolul|глава|"
    r"часть)\b[^\n]{0,80}$",
    re.IGNORECASE,
)
WS_RE = re.compile(r"\s+")

BlockType = Literal["h", "p", "quote"]
EmKind = Literal["i", "b"]


class Block(BaseModel):
    type: BlockType = "p"
    text: str
    level: int | None = None
    # Inline emphasis as [start, end, "i" | "b"] character ranges into `text`.
    em: list[tuple[int, int, EmKind]] | None = None


class ParsedChapter(BaseModel):
    title: str
    blocks: list[Block]


class UnsupportedFormat(Exception):
    """The file type is unknown or its optional parser library is not installed."""


class ParseError(Exception):
    """The file was recognised but contains no readable text."""


@dataclass
class ParsedDoc:
    title: str
    author: str = ""
    language: str = ""
    chapters: list[ParsedChapter] = field(default_factory=list)
    cover: bytes | None = None
    cover_ext: str = "jpg"
    format: str = ""


def clean(s: str) -> str:
    return WS_RE.sub(" ", s).strip()


def lang_code(s: str | None) -> str:
    """'en-US' / 'eng' / 'EN' → 'en' (best effort, ISO 639-1 when obvious)."""
    if not s:
        return ""
    s = s.strip().lower().replace("_", "-").split("-")[0]
    return ISO3_TO_2.get(s, s)[:10]


ISO3_TO_2 = {
    "eng": "en", "fre": "fr", "fra": "fr", "ger": "de", "deu": "de", "spa": "es",
    "rum": "ro", "ron": "ro", "rus": "ru", "ita": "it", "por": "pt", "dut": "nl",
    "nld": "nl", "pol": "pl", "ukr": "uk", "lat": "la", "gre": "el", "ell": "el",
    "swe": "sv", "fin": "fi", "dan": "da", "nor": "no", "hun": "hu", "cze": "cs",
    "ces": "cs", "chi": "zh", "zho": "zh", "jpn": "ja", "tur": "tr",
}  # fmt: skip


def decode_text(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    best = from_bytes(data).best()
    return str(best) if best else data.decode("utf-8", errors="replace")


def block_words(b: Block) -> int:
    return len(b.text.split())


def word_count(chapters: list[ParsedChapter]) -> int:
    return sum(block_words(b) for c in chapters for b in c.blocks)


def split_long(chapters: list[ParsedChapter]) -> list[ParsedChapter]:
    """Keep chapters small enough for smooth rendering; drop empty ones."""
    out: list[ParsedChapter] = []
    for ch in chapters:
        if not ch.blocks:
            continue
        parts: list[list[Block]] = [[]]
        n = 0
        for b in ch.blocks:
            w = block_words(b)
            if n + w > MAX_CHAPTER_WORDS and parts[-1]:
                parts.append([])
                n = 0
            parts[-1].append(b)
            n += w
        if len(parts) == 1:
            out.append(ch)
        else:
            out += [
                ParsedChapter(title=f"{ch.title} ({i + 1}/{len(parts)})", blocks=bs)
                for i, bs in enumerate(parts)
            ]
    return out


def chapters_from_paragraphs(
    paragraphs: list[str], first_title: str = "Start"
) -> list[ParsedChapter]:
    """Split plain paragraphs into chapters on 'Chapter X' / 'Part I'-style lines."""
    chapters: list[ParsedChapter] = []
    current = ParsedChapter(title=first_title, blocks=[])
    for p in paragraphs:
        if CHAPTER_RE.match(p) and len(p) < 90:
            if current.blocks:
                chapters.append(current)
            current = ParsedChapter(title=p, blocks=[Block(type="h", text=p, level=2)])
        else:
            current.blocks.append(Block(text=p))
    if current.blocks:
        chapters.append(current)
    return chapters
