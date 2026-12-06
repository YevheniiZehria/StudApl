"""Sample documents generated in code (no binary fixtures in the repo)."""

import base64
import io
from pathlib import Path

PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


def make_epub(tmp: Path, title: str = "My Book", with_cover: bool = True) -> bytes:
    from ebooklib import epub

    b = epub.EpubBook()
    b.set_identifier("id1")
    b.set_title(title)
    b.set_language("fr")
    b.add_author("Jane Doe")
    if with_cover:
        b.set_cover("cover.png", PNG_1PX)
    c1 = epub.EpubHtml(title="One", file_name="c1.xhtml")
    c1.content = (
        "<h1>One</h1><p>First paragraph with <em>italic words</em> inside.</p>"
        "<blockquote><p>A quoted line of text.</p></blockquote>"
    )
    c2 = epub.EpubHtml(title="Two", file_name="c2.xhtml")
    c2.content = "<h1>Two</h1><p>Second chapter text is here.</p>"
    for c in (c1, c2):
        b.add_item(c)
    b.toc = [c1, c2]
    b.add_item(epub.EpubNcx())
    b.add_item(epub.EpubNav())
    b.spine = ["nav", c1, c2]
    path = tmp / f"{abs(hash(title))}.epub"
    epub.write_epub(str(path), b)
    return path.read_bytes()


def make_pdf() -> bytes:
    import pymupdf

    doc = pymupdf.open()
    body = [
        ["Chapter One", "", "It was a remark-", "able morning in the town."],
        ["The second page continues", "with more text here."],
        ["Chapter Two", "", "Another story starts now."],
    ]
    for i, lines in enumerate(body):
        page = doc.new_page()
        page.insert_text((72, 30), "THE RUNNING HEADER", fontsize=9)
        y = 120
        for ln in lines:
            if ln:
                page.insert_text((72, y), ln, fontsize=12)
            y += 40 if not ln else 16
        page.insert_text((300, page.rect.height - 25), str(i + 1), fontsize=9)
    doc.set_toc([[1, "Chapter One", 1], [1, "Chapter Two", 3]])
    doc.set_metadata({"title": "PDF Sample", "author": "Ann Author"})
    return doc.tobytes()


def make_docx() -> bytes:
    import docx

    d = docx.Document()
    d.core_properties.title = "Docx Sample"
    d.core_properties.author = "Bob Writer"
    d.add_heading("Introduction", level=1)
    p = d.add_paragraph("Plain text then ")
    p.add_run("bold part").bold = True
    p.add_run(" and the end.")
    d.add_heading("A subsection", level=3)
    d.add_paragraph("First item", style="List Bullet")
    d.add_heading("Second Chapter", level=1)
    d.add_paragraph("Body of the second chapter.")
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def make_fb2() -> bytes:
    cover = base64.b64encode(PNG_1PX).decode()
    return f"""<?xml version="1.0" encoding="utf-8"?>
<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0"
             xmlns:l="http://www.w3.org/1999/xlink">
  <description><title-info>
    <author><first-name>Лев</first-name><last-name>Толстой</last-name></author>
    <book-title>Война и мир</book-title><lang>ru</lang>
    <coverpage><image l:href="#cover.png"/></coverpage>
  </title-info></description>
  <body>
    <section><title><p>Глава 1</p></title>
      <p>Первый абзац текста.</p>
      <epigraph><p>Цитата в эпиграфе.</p></epigraph>
    </section>
    <section><title><p>Глава 2</p></title><p>Второй абзац.</p></section>
  </body>
  <binary id="cover.png" content-type="image/png">{cover}</binary>
</FictionBook>""".encode()


MARKDOWN = b"""---
layout: post
---
# The Title

Intro paragraph with *emphasis* and **strong** and a [link](http://x).

## Part Two

> A quote
> continues here.

- item one
- item two
"""

TXT_RO_CP1250 = (
    "Capitolul 1\n\nŞtiinţa şi înţelepciunea sunt importante pentru toţi.\n\n"
    "Aceasta este o propoziţie în limba română cu diacritice.\n\n"
    "Capitolul 2\n\nAltă poveste începe aici, frumoasă şi lungă.\n\nSfârşit.\n"
).encode("cp1250")

TXT_RU_CP1251 = (
    "Глава 1\n\nЭто первый абзац русского текста о жизни.\n\n"
    "Второй абзац продолжает историю героя.\n\nГлава 2\n\nТретий абзац.\n\nКонец.\n"
).encode("cp1251")

RTF = rb"{\rtf1\ansi{\fonttbl\f0 Times;}\f0 Hello RTF world.\par\par Second paragraph here.\par}"

HTML = b"""<!doctype html><html lang="de"><head><title>Seite</title>
<meta name="author" content="Max M"></head><body>
<nav>Menu Home About</nav><script>var x=1;</script>
<article><h1>Kapitel Eins</h1><p>Ein <b>kurzer</b> Absatz.</p>
<h2>Kapitel Zwei</h2><p>Noch ein Absatz.</p></article>
<footer>Copyright</footer></body></html>"""
