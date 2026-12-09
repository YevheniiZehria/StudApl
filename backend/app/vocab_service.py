import json
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Book, Context, Word
from .schemas import ContextOut, WordOut

_APOS = str.maketrans({"’": "'", "‘": "'"})


def normalize(text: str) -> str:
    """Canonical lookup key for a word/phrase: lowercase, straight quotes, single spaces."""
    t = text.translate(_APOS).lower().strip()
    t = re.sub(r"\s+", " ", t)
    return t.strip(" .,;:!?\"'()[]{}«»“”—–-")


def forms_of(w: Word) -> list[str]:
    return json.loads(w.forms_json or "[]")


def to_out(w: Word) -> WordOut:
    return WordOut(
        id=w.id,
        lemma=w.lemma,
        lang=w.lang,
        forms=forms_of(w),
        is_phrase=w.is_phrase,
        status=w.status,  # pyright: ignore[reportArgumentType]
        translation=w.translation,
        explanation=w.explanation,
        pos=w.pos,
        ipa=w.ipa,
        created_at=w.created_at,
        due_at=w.due_at,
        reps=w.reps,
        contexts=[ContextOut.model_validate(c) for c in w.contexts],
    )


def form_statuses(db: Session, lang: str, detail: bool = False) -> dict[str, str]:
    out: dict[str, str] = {}
    for w in db.scalars(select(Word).where(Word.lang == lang, Word.is_phrase.is_(False))):
        st = "new" if detail and w.status == "learning" and w.reps == 0 else w.status
        for f in [w.lemma, *forms_of(w)]:
            out[f] = st
    return out


def find_word(db: Session, lang: str, text_norm: str) -> Word | None:
    """Find a saved word by lemma or by any surface form seen before."""
    word = db.scalar(select(Word).where(Word.lang == lang, Word.lemma == text_norm))
    if word:
        return word
    needle = json.dumps(text_norm, ensure_ascii=False)
    q = select(Word).where(Word.lang == lang, Word.forms_json.contains(needle)).limit(1)
    return db.scalar(q)


def record_lookup(
    db: Session,
    *,
    text_norm: str,
    lemma: str,
    lang: str,
    translation: str,
    explanation: str,
    pos: str,
    ipa: str,
    sentence: str,
    book_id: int | None,
) -> Word:
    """Save/refresh the word in the vocabulary bank with this sentence as context."""
    lemma_n = normalize(lemma) or text_norm
    word = db.scalar(select(Word).where(Word.lang == lang, Word.lemma == lemma_n))
    if word is None:
        # The surface form may already belong to a word saved under another lemma.
        word = find_word(db, lang, text_norm)
    if word is None:
        word = Word(
            lemma=lemma_n,
            lang=lang,
            is_phrase=" " in text_norm,
            status="learning",
            translation=translation,
            explanation=explanation,
            pos=pos,
            ipa=ipa,
            forms_json="[]",
        )
        db.add(word)
    elif not word.translation:
        word.translation, word.explanation, word.pos, word.ipa = translation, explanation, pos, ipa

    forms = forms_of(word)
    for f in (text_norm, lemma_n):
        if f not in forms:
            forms.append(f)
    word.forms_json = json.dumps(forms, ensure_ascii=False)
    db.flush()

    sentence = sentence.strip()
    if sentence and not any(c.sentence == sentence for c in word.contexts):
        book = db.get(Book, book_id) if book_id else None
        word.contexts.append(
            Context(
                sentence=sentence,
                book_id=book.id if book else None,
                book_title=book.title if book else "",
            )
        )
    db.commit()
    return word
