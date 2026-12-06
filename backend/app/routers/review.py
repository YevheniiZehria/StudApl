from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Word, utcnow
from ..schemas import ReviewIn, WordOut
from ..settings_store import get_settings
from ..vocab_service import to_out

router = APIRouter(prefix="/review", tags=["review"])

KNOWN_AFTER_DAYS = 21  # a card that reaches this interval is considered mastered


def schedule(word: Word, grade: str) -> None:
    """Simplified SM-2: adjust ease/interval, promote to known when mastered."""
    now = utcnow()
    if grade == "known":
        word.status = "known"
        word.reps += 1
        return
    if grade == "again":
        word.ease = max(1.3, word.ease - 0.2)
        word.interval_days = 0
        word.due_at = now + timedelta(minutes=10)
        return
    if grade == "hard":
        word.ease = max(1.3, word.ease - 0.15)
        word.interval_days = max(0.5, word.interval_days * 1.2)
    else:  # good
        word.interval_days = 1 if word.interval_days < 1 else word.interval_days * word.ease
    word.reps += 1
    word.due_at = now + timedelta(days=word.interval_days)
    if word.interval_days >= KNOWN_AFTER_DAYS:
        word.status = "known"


@router.get("/due", response_model=list[WordOut])
def due(limit: int = 20, all: bool = False, lang: str | None = None, db: Session = Depends(get_db)):
    lang = lang or get_settings(db)["src_lang"]
    q = (
        select(Word)
        .where(Word.lang == lang, Word.status == "learning")
        .options(selectinload(Word.contexts))
        .order_by(Word.due_at)
        .limit(min(limit, 200))
    )
    if not all:
        q = q.where(Word.due_at <= utcnow())
    return [to_out(w) for w in db.scalars(q)]


@router.post("/{word_id}", response_model=WordOut)
def answer(word_id: int, body: ReviewIn, db: Session = Depends(get_db)):
    word = db.get(Word, word_id)
    if not word:
        raise HTTPException(404, "Word not found")
    schedule(word, body.grade)
    db.commit()
    return to_out(word)
