import json
import re
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Book, Chapter, Context
from .schemas import CoverageOut
from .vocab_service import form_statuses, normalize

WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*(?:-[^\W\d_]+)*")
# Parsed books are immutable once imported, so token counts are cached per book.
_tokens: dict[tuple[int, int], Counter[str]] = {}


def book_tokens(db: Session, book: Book) -> Counter[str]:
    key = (book.id, book.chapter_count)
    if key not in _tokens:
        counts: Counter[str] = Counter()
        rows = db.scalars(select(Chapter.content_blocks_json).where(Chapter.book_id == book.id))
        for raw in rows:
            for block in json.loads(raw or "[]"):
                counts.update(normalize(m) for m in WORD.findall(block.get("text", "")))
        _tokens[key] = counts
    return _tokens[key]


def coverage(db: Session, default_lang: str) -> dict[int, CoverageOut]:
    saved = dict(
        db.execute(
            select(Context.book_id, func.count(func.distinct(Context.word_id)))
            .where(Context.book_id.is_not(None))
            .group_by(Context.book_id)
        ).all()
    )
    statuses: dict[str, dict[str, str]] = {}
    out: dict[int, CoverageOut] = {}
    for book in db.scalars(select(Book)):
        lang = book.language or default_lang
        if lang not in statuses:
            statuses[lang] = form_statuses(db, lang)
        st = statuses[lang]
        counts = book_tokens(db, book)
        total = sum(counts.values())
        unknown = sum(n for w, n in counts.items() if st.get(w) in ("learning", "new"))
        pct = round(100 * (total - unknown) / total) if total else 100
        out[book.id] = CoverageOut(coverage=pct, saved=saved.get(book.id, 0))
    return out
