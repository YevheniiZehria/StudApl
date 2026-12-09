import asyncio
import json
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..coverage import coverage
from ..db import get_db
from ..library_service import save_parsed
from ..models import Book, Chapter, utcnow
from ..parsers.base import Block, ParsedChapter, ParsedDoc, ParseError, UnsupportedFormat
from ..parsers.base import split_long as split_chapters
from ..parsers.base import word_count as count_words
from ..parsers.document_router import available_formats, parse
from ..schemas import (
    BookConfirmIn,
    BookFull,
    BookOut,
    BookPatchIn,
    BookPreview,
    BookTextIn,
    ChapterOut,
    CoverageOut,
    ProgressIn,
    TocEntry,
)
from ..settings_store import get_settings

router = APIRouter(prefix="/books", tags=["books"])

MAX_UPLOAD = 300 * 1024 * 1024
PENDING_TTL = 600  # seconds a previewed upload waits for confirmation
_pending: dict[str, tuple[float, ParsedDoc]] = {}


def _covers_dir(request: Request) -> Path:
    return request.app.state.covers_dir


async def _parse_upload(file: UploadFile) -> ParsedDoc:
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File is too large.")
    try:
        return await asyncio.to_thread(parse, data, file.filename or "book")
    except UnsupportedFormat as e:
        raise HTTPException(415, str(e)) from e
    except ParseError as e:
        raise HTTPException(422, str(e)) from e


@router.get("", response_model=list[BookOut])
def list_books(db: Session = Depends(get_db)):
    q = select(Book).order_by(Book.last_opened_at.desc().nulls_last(), Book.created_at.desc())
    return db.scalars(q).all()


@router.get("/coverage", response_model=dict[int, CoverageOut])
def books_coverage(db: Session = Depends(get_db)):
    """Per-book lexical coverage vs. the vocab bank, for the library badges."""
    return coverage(db, get_settings(db)["src_lang"])


@router.get("/formats")
def formats():
    return {"formats": available_formats()}


@router.post("", response_model=BookOut)
async def upload_book(file: UploadFile, request: Request, db: Session = Depends(get_db)):
    """One-shot import with auto-detected metadata."""
    doc = await _parse_upload(file)
    s = get_settings(db)
    return save_parsed(
        db,
        doc,
        covers_dir=_covers_dir(request),
        language=doc.language or s["src_lang"],
        target_language=s["tgt_lang"],
    )


@router.post("/preview", response_model=BookPreview)
async def preview_book(file: UploadFile, db: Session = Depends(get_db)):
    """Parse a file and return detected metadata; finish with POST /books/confirm."""
    doc = await _parse_upload(file)
    now = time.monotonic()
    for k in [k for k, (t, _) in _pending.items() if now - t > PENDING_TTL]:
        _pending.pop(k, None)
    upload_id = uuid.uuid4().hex
    _pending[upload_id] = (now, doc)
    return BookPreview(
        upload_id=upload_id,
        title=doc.title,
        author=doc.author,
        language=doc.language or get_settings(db)["src_lang"],
        format=doc.format,
        chapter_count=len(doc.chapters),
        word_count=count_words(doc.chapters),
    )


@router.post("/confirm", response_model=BookOut)
def confirm_book(body: BookConfirmIn, request: Request, db: Session = Depends(get_db)):
    item = _pending.pop(body.upload_id, None)
    if item is None:
        raise HTTPException(404, "Import expired, please add the file again.")
    s = get_settings(db)
    return save_parsed(
        db,
        item[1],
        covers_dir=_covers_dir(request),
        title=body.title,
        author=body.author,
        language=body.language or s["src_lang"],
        target_language=body.target_language or s["tgt_lang"],
    )


@router.post("/text", response_model=BookOut)
def upload_text_book(body: BookTextIn, request: Request, db: Session = Depends(get_db)):
    """Pre-extracted text (renderer-side pdf.js fallback)."""
    chapters = [
        ParsedChapter(
            title=c.title, blocks=[Block(text=p.strip()) for p in c.paragraphs if p.strip()]
        )
        for c in body.chapters
    ]
    chapters = split_chapters(chapters)
    if not chapters:
        raise HTTPException(422, "No readable text found in this file.")
    s = get_settings(db)
    doc = ParsedDoc(title=body.title, author=body.author, chapters=chapters, format=body.format)
    return save_parsed(
        db,
        doc,
        covers_dir=_covers_dir(request),
        language=s["src_lang"],
        target_language=s["tgt_lang"],
    )


def _get(db: Session, book_id: int) -> Book:
    book = db.get(Book, book_id)
    if not book:
        raise HTTPException(404, "Book not found")
    return book


@router.get("/{book_id}", response_model=BookFull)
def get_book(book_id: int, db: Session = Depends(get_db)):
    book = _get(db, book_id)
    book.last_opened_at = utcnow()
    db.commit()
    rows = db.execute(
        select(Chapter.chapter_index, Chapter.title)
        .where(Chapter.book_id == book_id)
        .order_by(Chapter.chapter_index)
    ).all()
    out = BookOut.model_validate(book).model_dump()
    return BookFull(**out, toc=[TocEntry(index=i, title=t) for i, t in rows])


@router.get("/{book_id}/chapters/{index}", response_model=ChapterOut)
def get_chapter(book_id: int, index: int, db: Session = Depends(get_db)):
    ch = db.scalar(
        select(Chapter).where(Chapter.book_id == book_id, Chapter.chapter_index == index)
    )
    if not ch:
        raise HTTPException(404, "Chapter not found")
    return ChapterOut(index=index, title=ch.title, blocks=json.loads(ch.content_blocks_json))


@router.get("/{book_id}/cover")
def get_cover(book_id: int, db: Session = Depends(get_db)):
    book = _get(db, book_id)
    if not book.cover_path or not Path(book.cover_path).is_file():
        raise HTTPException(404, "No cover")
    return FileResponse(book.cover_path, headers={"Cache-Control": "max-age=86400"})


@router.patch("/{book_id}", response_model=BookOut)
def patch_book(book_id: int, body: BookPatchIn, db: Session = Depends(get_db)):
    book = _get(db, book_id)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(book, k, v)
    db.commit()
    return book


@router.patch("/{book_id}/progress", response_model=BookOut)
def save_progress(book_id: int, body: ProgressIn, db: Session = Depends(get_db)):
    book = _get(db, book_id)
    book.progress_chapter = min(body.chapter, max(book.chapter_count - 1, 0))
    book.progress_fraction = body.fraction
    db.commit()
    return book


@router.delete("/{book_id}", status_code=204)
def delete_book(book_id: int, db: Session = Depends(get_db)):
    book = db.get(Book, book_id)
    if book:
        if book.cover_path:
            Path(book.cover_path).unlink(missing_ok=True)
        db.delete(book)
        db.commit()
