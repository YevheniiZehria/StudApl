"""Plain text and RTF adapters."""

import re

from .base import ParsedDoc, UnsupportedFormat, chapters_from_paragraphs, clean, decode_text


def _text_doc(text: str, fallback_title: str, fmt: str) -> ParsedDoc:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Blank lines separate paragraphs when the file has them; otherwise every line does.
    blocks = re.split(r"\n\s*\n", text) if text.count("\n\n") > 3 else text.split("\n")
    paragraphs = [clean(b) for b in blocks if clean(b)]
    return ParsedDoc(
        title=fallback_title, chapters=chapters_from_paragraphs(paragraphs), format=fmt
    )


def parse_txt(data: bytes, fallback_title: str) -> ParsedDoc:
    return _text_doc(decode_text(data), fallback_title, "txt")


def parse_rtf(data: bytes, fallback_title: str) -> ParsedDoc:
    try:
        from striprtf.striprtf import rtf_to_text
    except ImportError as e:
        raise UnsupportedFormat("RTF support needs the 'striprtf' package.") from e
    # RTF is 7-bit ASCII; non-ASCII chars are \'xx / \uN escapes handled by striprtf.
    raw = data.decode("latin-1")
    return _text_doc(rtf_to_text(raw, errors="ignore"), fallback_title, "rtf")
