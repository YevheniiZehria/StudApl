"""Word .docx adapter (python-docx)."""

import io

from .base import Block, EmKind, ParsedChapter, ParsedDoc, UnsupportedFormat, clean, lang_code


def parse_docx(data: bytes, fallback_title: str) -> ParsedDoc:
    try:
        import docx
    except ImportError as e:
        raise UnsupportedFormat("DOCX support needs the 'python-docx' package.") from e

    d = docx.Document(io.BytesIO(data))
    chapters: list[ParsedChapter] = []
    current = ParsedChapter(title="Start", blocks=[])
    for para in d.paragraphs:
        style = (para.style.name if para.style is not None else "") or ""
        # Build text from runs so bold/italic ranges are known.
        text, em = "", []
        for run in para.runs:
            t = run.text
            if not t:
                continue
            kind: EmKind | None = "b" if run.bold else "i" if run.italic else None
            if kind:
                em.append((len(text), len(text) + len(t), kind))
            text += t
        if not text.strip():
            continue
        lead = len(text) - len(text.lstrip())
        stripped = text.strip()
        em_final: list[tuple[int, int, EmKind]] = []
        for s, e, k in em:
            s, e = max(s - lead, 0), min(e - lead, len(stripped))
            if e > s and stripped[s:e].strip():
                em_final.append((s, e, k))

        if style.startswith("Heading") or style == "Title":
            digits = "".join(c for c in style if c.isdigit())
            level = int(digits) if digits else 1
            if level <= 2 or style == "Title":
                if current.blocks:
                    chapters.append(current)
                current = ParsedChapter(title=clean(stripped)[:300], blocks=[])
            current.blocks.append(Block(type="h", text=clean(stripped), level=level))
        elif style.startswith("List"):
            current.blocks.append(
                Block(text="• " + stripped, em=[(s + 2, e + 2, k) for s, e, k in em_final] or None)
            )
        elif style in ("Quote", "Intense Quote"):
            current.blocks.append(Block(type="quote", text=stripped, em=em_final or None))
        else:
            current.blocks.append(Block(text=stripped, em=em_final or None))
    if current.blocks:
        chapters.append(current)

    props = d.core_properties
    return ParsedDoc(
        title=clean(props.title or "") or fallback_title,
        author=clean(props.author or ""),
        language=lang_code(props.language),
        chapters=chapters,
        format="docx",
    )
