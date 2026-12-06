"""Detect a document's format (magic bytes + extension) and dispatch to its adapter."""

import importlib.util
import io
import zipfile
from collections.abc import Callable
from pathlib import Path

from .base import ParsedDoc, ParseError, UnsupportedFormat, split_long

Adapter = Callable[[bytes, str], ParsedDoc]

EXTENSIONS = {
    ".epub": "epub",
    ".pdf": "pdf",
    ".docx": "docx",
    ".fb2": "fb2",
    ".html": "html",
    ".htm": "html",
    ".xhtml": "html",
    ".md": "md",
    ".markdown": "md",
    ".txt": "txt",
    ".text": "txt",
    ".rtf": "rtf",
}

# Optional third-party module each format needs (None = always available).
REQUIRES = {"pdf": "pymupdf", "docx": "docx", "rtf": "striprtf"}


def _adapter(fmt: str) -> Adapter:
    # Imported lazily so a missing optional library only disables its own format.
    if fmt == "epub":
        from .epub import parse_epub as f
    elif fmt == "pdf":
        from .pdf import parse_pdf as f
    elif fmt == "docx":
        from .docx import parse_docx as f
    elif fmt == "fb2":
        from .fb2 import parse_fb2 as f
    elif fmt == "html":
        from .html import parse_html as f
    elif fmt == "md":
        from .markdown import parse_markdown as f
    elif fmt == "rtf":
        from .text import parse_rtf as f
    elif fmt == "txt":
        from .text import parse_txt as f
    else:
        raise UnsupportedFormat(f"Unsupported file type: {fmt or 'unknown'}")
    return f


def _module_available(name: str) -> bool:
    if importlib.util.find_spec(name) is not None:
        return True
    return name == "pymupdf" and importlib.util.find_spec("fitz") is not None


def available_formats() -> list[str]:
    fmts = sorted(set(EXTENSIONS.values()))
    return [f for f in fmts if f not in REQUIRES or _module_available(REQUIRES[f])]


def detect(data: bytes, filename: str) -> str:
    head = data[:1024]
    ext_fmt = EXTENSIONS.get(Path(filename).suffix.lower(), "")
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"{\\rtf"):
        return "rtf"
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = set(z.namelist())
                if "mimetype" in names and z.read("mimetype").strip() == b"application/epub+zip":
                    return "epub"
                if "META-INF/container.xml" in names:
                    return "epub"
                if "word/document.xml" in names:
                    return "docx"
        except zipfile.BadZipFile:
            pass
        return ext_fmt if ext_fmt in ("epub", "docx") else ""
    low = head.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if b"<fictionbook" in low:
        return "fb2"
    if low.startswith((b"<!doctype html", b"<html")) or (b"<html" in low and ext_fmt != "md"):
        return "html"
    if ext_fmt in ("md", "txt", "html", "fb2"):
        return ext_fmt
    if b"\x00" in head:
        return ""  # unknown binary
    # Unknown extensions (.doc, .mobi…) are rejected; extension-less text files are read.
    return "txt" if not Path(filename).suffix else ""


def parse(data: bytes, filename: str) -> ParsedDoc:
    fmt = detect(data, filename)
    if not fmt:
        raise UnsupportedFormat(f"Unsupported file type: {Path(filename).suffix or 'unknown'}")
    stem = Path(filename).stem or "Untitled"
    try:
        doc = _adapter(fmt)(data, stem)
    except (UnsupportedFormat, ParseError):
        raise
    except Exception as e:  # malformed file deep inside a third-party parser
        raise ParseError(f"Could not read this file: {e}") from e
    doc.format = fmt
    doc.chapters = split_long(doc.chapters)
    if not doc.chapters:
        raise ParseError("No readable text found in this file.")
    return doc
