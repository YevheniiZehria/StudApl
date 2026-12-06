from pathlib import Path

import pytest

from app.parsers import document_router
from app.parsers.base import ParseError, UnsupportedFormat
from app.parsers.document_router import detect, parse

from . import samples


def texts(doc, i: int) -> list[str]:
    return [b.text for b in doc.chapters[i].blocks]


def all_text(doc) -> str:
    return " ".join(b.text for c in doc.chapters for b in c.blocks)


def test_detect_by_magic_bytes_beats_extension(tmp_path: Path):
    assert detect(samples.make_epub(tmp_path), "wrong.txt") == "epub"
    assert detect(samples.make_pdf(), "book.epub") == "pdf"
    assert detect(samples.make_docx(), "x.bin") == "docx"
    assert detect(samples.make_fb2(), "a.xml") == "fb2"
    assert detect(samples.RTF, "a.txt") == "rtf"
    assert detect(samples.HTML, "page") == "html"
    assert detect(samples.MARKDOWN, "a.md") == "md"
    assert detect(b"plain", "notes") == "txt"
    assert detect(b"\x00\x01binary", "x.mobi") == ""


def test_epub(tmp_path: Path):
    doc = parse(samples.make_epub(tmp_path), "b.epub")
    assert (doc.title, doc.author, doc.language, doc.format) == (
        "My Book",
        "Jane Doe",
        "fr",
        "epub",
    )
    assert [c.title for c in doc.chapters] == ["One", "Two"]
    blocks = doc.chapters[0].blocks
    assert blocks[0].type == "h"
    p = blocks[1]
    assert p.em and p.text[p.em[0][0] : p.em[0][1]] == "italic words"
    assert blocks[2].type == "quote"
    assert doc.cover == samples.PNG_1PX and doc.cover_ext == "png"


def test_pdf_headers_hyphens_and_toc():
    doc = parse(samples.make_pdf(), "s.pdf")
    assert (doc.title, doc.author) == ("PDF Sample", "Ann Author")
    assert [c.title for c in doc.chapters] == ["Chapter One", "Chapter Two"]
    text = all_text(doc)
    assert "remarkable morning" in text
    assert "RUNNING HEADER" not in text
    # paragraph continued across the page break is merged; page numbers removed
    assert any("town. The second page" in t or "The second page" in t for t in texts(doc, 0))
    assert not any(t.strip().isdigit() for t in texts(doc, 0) + texts(doc, 1))


def test_docx_headings_lists_bold():
    doc = parse(samples.make_docx(), "d.docx")
    assert (doc.title, doc.author) == ("Docx Sample", "Bob Writer")
    assert [c.title for c in doc.chapters] == ["Introduction", "Second Chapter"]
    blocks = doc.chapters[0].blocks
    para = blocks[1]
    assert para.em and para.text[para.em[0][0] : para.em[0][1]] == "bold part"
    assert para.em[0][2] == "b"
    assert any(b.type == "h" and b.level == 3 for b in blocks)
    assert "• First item" in [b.text for b in blocks]


def test_fb2():
    doc = parse(samples.make_fb2(), "w.fb2")
    assert (doc.title, doc.author, doc.language) == ("Война и мир", "Лев Толстой", "ru")
    assert [c.title for c in doc.chapters] == ["Глава 1", "Глава 2"]
    assert any(b.type == "quote" for b in doc.chapters[0].blocks)
    assert doc.cover == samples.PNG_1PX


def test_markdown():
    doc = parse(samples.MARKDOWN, "n.md")
    assert doc.title == "The Title"
    assert [c.title for c in doc.chapters] == ["The Title", "Part Two"]
    intro = doc.chapters[0].blocks[1]
    assert intro.text == "Intro paragraph with emphasis and strong and a link."
    assert intro.em == [(21, 29, "i"), (34, 40, "b")]
    quote = doc.chapters[1].blocks[1]
    assert quote.type == "quote" and quote.text == "A quote continues here."
    assert "• item two" in texts(doc, 1)
    assert "layout" not in all_text(doc)


@pytest.mark.parametrize(
    ("data", "needle", "titles"),
    [
        (samples.TXT_RO_CP1250, "Ştiinţa şi înţelepciunea", ["Capitolul 1", "Capitolul 2"]),
        (samples.TXT_RU_CP1251, "русского текста", ["Глава 1", "Глава 2"]),
    ],
)
def test_txt_encodings(data: bytes, needle: str, titles: list[str]):
    doc = parse(data, "t.txt")
    assert needle in all_text(doc)
    assert [c.title for c in doc.chapters] == titles


def test_rtf_and_html():
    rtf = parse(samples.RTF, "r.rtf")
    assert "Hello RTF world." in all_text(rtf) and "\\par" not in all_text(rtf)
    html = parse(samples.HTML, "p.html")
    assert html.language == "de" and html.author == "Max M"
    assert [c.title for c in html.chapters] == ["Kapitel Eins", "Kapitel Zwei"]
    assert "Menu" not in all_text(html) and "var x" not in all_text(html)


def test_errors(monkeypatch):
    with pytest.raises(UnsupportedFormat):
        parse(b"\x00\x01", "x.mobi")
    with pytest.raises(ParseError):
        parse(b"%PDF-1.4 garbage", "broken.pdf")

    def missing(fmt: str):
        raise UnsupportedFormat("DOCX support needs the 'python-docx' package.")

    monkeypatch.setattr(document_router, "_adapter", missing)
    with pytest.raises(UnsupportedFormat, match="python-docx"):
        parse(samples.make_docx(), "d.docx")


def test_available_formats():
    fmts = document_router.available_formats()
    assert {"epub", "pdf", "docx", "fb2", "html", "md", "rtf", "txt"} <= set(fmts)
