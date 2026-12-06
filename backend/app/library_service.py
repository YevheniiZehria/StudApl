"""Persist a ParsedDoc as a Book + Chapter rows (shared by uploads and online installs)."""

import json
from pathlib import Path

from sqlalchemy.orm import Session

from .models import Book, Chapter
from .parsers.base import ParsedDoc, word_count

COVER_EXTS = {"jpg", "jpeg", "png", "gif", "webp"}


def save_parsed(
    db: Session,
    doc: ParsedDoc,
    *,
    covers_dir: Path,
    title: str | None = None,
    author: str | None = None,
    language: str = "",
    target_language: str = "",
    source: str = "upload",
    external_id: str = "",
    cover: bytes | None = None,
    cover_ext: str | None = None,
) -> Book:
    book = Book(
        title=(title or doc.title or "Untitled")[:500],
        author=(author if author is not None else doc.author)[:300],
        format=doc.format,
        chapter_count=len(doc.chapters),
        word_count=word_count(doc.chapters),
        language=(language or doc.language)[:10],
        target_language=target_language[:10],
        source=source,
        external_id=external_id[:200],
    )
    db.add(book)
    db.flush()
    for i, ch in enumerate(doc.chapters):
        blocks = [b.model_dump(exclude_none=True) for b in ch.blocks]
        db.add(
            Chapter(
                book_id=book.id,
                chapter_index=i,
                title=ch.title[:500],
                content_blocks_json=json.dumps(blocks, ensure_ascii=False),
            )
        )
    data = cover or doc.cover
    ext = (cover_ext or doc.cover_ext or "jpg").lower()
    if data:
        ext = ext if ext in COVER_EXTS else "jpg"
        covers_dir.mkdir(parents=True, exist_ok=True)
        path = covers_dir / f"{book.id}.{ext}"
        path.write_bytes(data)
        book.cover_path = str(path)
    db.commit()
    return book
