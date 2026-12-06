from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Word
from ..schemas import StatusIn, WordOut
from ..settings_store import get_settings
from ..vocab_service import forms_of, to_out

router = APIRouter(prefix="/vocab", tags=["vocab"])


@router.get("", response_model=list[WordOut])
def list_words(
    status: str | None = None,
    q: str = "",
    lang: str | None = None,
    db: Session = Depends(get_db),
):
    lang = lang or get_settings(db)["src_lang"]
    query = select(Word).where(Word.lang == lang).options(selectinload(Word.contexts))
    if status:
        query = query.where(Word.status == status)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        query = query.where(Word.lemma.like(like) | Word.translation.like(like))
    return [to_out(w) for w in db.scalars(query.order_by(Word.created_at.desc()))]


@router.get("/statuses")
def statuses(lang: str | None = None, db: Session = Depends(get_db)) -> dict[str, str]:
    """Map of every known surface form -> status, used to style words in the reader."""
    lang = lang or get_settings(db)["src_lang"]
    out: dict[str, str] = {}
    for w in db.scalars(select(Word).where(Word.lang == lang, Word.is_phrase.is_(False))):
        for f in [w.lemma, *forms_of(w)]:
            out[f] = w.status
    return out


@router.get("/stats")
def stats(lang: str | None = None, db: Session = Depends(get_db)) -> dict[str, int]:
    lang = lang or get_settings(db)["src_lang"]
    rows = db.execute(
        select(Word.status, func.count()).where(Word.lang == lang).group_by(Word.status)
    ).all()
    counts = {"learning": 0, "known": 0}
    counts.update({str(s): int(n) for s, n in rows})
    return counts


@router.patch("/{word_id}", response_model=WordOut)
def set_status(word_id: int, body: StatusIn, db: Session = Depends(get_db)):
    word = db.get(Word, word_id)
    if not word:
        raise HTTPException(404, "Word not found")
    word.status = body.status
    db.commit()
    return to_out(word)


@router.delete("/{word_id}", status_code=204)
def delete_word(word_id: int, db: Session = Depends(get_db)):
    word = db.get(Word, word_id)
    if word:
        db.delete(word)
        db.commit()
