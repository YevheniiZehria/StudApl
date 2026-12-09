import hashlib
import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai import AIError, Explanation, Nuance
from ..db import get_db
from ..models import Book, LookupCache
from ..schemas import LookupIn, LookupOut, NuanceOut
from ..settings_store import get_settings
from ..vocab_service import find_word, forms_of, normalize, record_lookup

router = APIRouter(prefix="/lookup", tags=["lookup"])


def _keys(src: str, tgt: str, text_norm: str, sentence: str) -> tuple[str, str]:
    base = f"{src}|{tgt}|{text_norm}|"
    h = hashlib.sha1(sentence.strip().encode()).hexdigest()[:16] if sentence.strip() else "*"
    return base + h, base + "*"


def _cache_get(db: Session, key: str) -> Explanation | None:
    row = db.scalar(select(LookupCache).where(LookupCache.key == key))
    return Explanation(**json.loads(row.payload)) if row else None


def _cache_put(db: Session, key: str, exp: Explanation, overwrite: bool = True) -> None:
    payload = json.dumps(exp.__dict__, ensure_ascii=False)
    row = db.scalar(select(LookupCache).where(LookupCache.key == key))
    if row is None:
        db.add(LookupCache(key=key, payload=payload))
    elif overwrite:
        row.payload = payload


def _langs(db: Session, s: dict[str, str], book_id: int | None) -> tuple[str, str]:
    """Book-specific languages when the book has them, else the global settings."""
    book = db.get(Book, book_id) if book_id is not None else None
    src = (book.language if book else "") or s["src_lang"]
    tgt = (book.target_language if book else "") or s["tgt_lang"]
    return src, tgt


@router.get("/cached", response_model=LookupOut)
def cached(
    text: str, sentence: str = "", book_id: int | None = None, db: Session = Depends(get_db)
):
    """Instant, side-effect-free cache read used to render the popover immediately."""
    src, tgt = _langs(db, get_settings(db), book_id)
    text_norm = normalize(text)
    exact_key, generic_key = _keys(src, tgt, text_norm, sentence)
    exp, source = _cache_get(db, exact_key), "cache"
    if exp is None:
        exp, source = _cache_get(db, generic_key), "cache-generic"
    word = find_word(db, src, text_norm)
    if exp is None and word is not None and word.translation:
        # Saved in the vocab bank but never cached under these languages: still instant.
        exp, source = (
            Explanation(
                lemma=word.lemma,
                translation=word.translation,
                explanation=word.explanation,
                pos=word.pos,
                ipa=word.ipa,
            ),
            "vocab",
        )
    if exp is None:
        raise HTTPException(404, "Not cached")
    return LookupOut(
        text=text,
        source=source,  # pyright: ignore[reportArgumentType]
        word_id=word.id if word else None,
        status=word.status if word else None,  # pyright: ignore[reportArgumentType]
        forms=forms_of(word) if word else [text_norm],
        **exp.__dict__,
    )


@router.post("", response_model=LookupOut)
async def lookup(body: LookupIn, request: Request, db: Session = Depends(get_db)):
    s = get_settings(db)
    src, tgt = _langs(db, s, body.book_id)
    text = " ".join(body.text.split())
    text_norm = normalize(text)
    if not text_norm:
        raise HTTPException(422, "Nothing to look up.")
    exact_key, generic_key = _keys(src, tgt, text_norm, body.sentence)

    exp, source = _cache_get(db, exact_key), "cache"
    if exp is None:
        provider = request.app.state.provider_factory(s, request.app.state.secrets)
        try:
            exp, source = await provider.explain(text, body.sentence, src, tgt), "ai"
            _cache_put(db, exact_key, exp)
            _cache_put(db, generic_key, exp, overwrite=False)
            db.commit()
        except AIError as e:
            exp, source = _cache_get(db, generic_key), "cache-generic"
            if exp is None:
                raise HTTPException(502, str(e)) from e

    word = record_lookup(
        db,
        text_norm=text_norm,
        lang=src,
        sentence=body.sentence,
        book_id=body.book_id,
        **exp.__dict__,
    )
    return LookupOut(
        text=text,
        source=source,  # pyright: ignore[reportArgumentType]
        word_id=word.id,
        status=word.status,  # pyright: ignore[reportArgumentType]
        forms=forms_of(word),
        **exp.__dict__,
    )


@router.post("/prefetch", status_code=204)
async def prefetch(body: LookupIn, request: Request, db: Session = Depends(get_db)):
    """Warm the lookup cache in the background. Does NOT add the word to the vocab bank."""
    s = get_settings(db)
    src, tgt = _langs(db, s, body.book_id)
    text = " ".join(body.text.split())
    text_norm = normalize(text)
    if not text_norm:
        return Response(status_code=204)
    exact_key, generic_key = _keys(src, tgt, text_norm, body.sentence)
    if _cache_get(db, exact_key) is not None:
        return Response(status_code=204)
    provider = request.app.state.provider_factory(s, request.app.state.secrets)
    try:
        exp = await provider.explain(text, body.sentence, src, tgt)
    except AIError as e:
        raise HTTPException(502, str(e)) from e
    _cache_put(db, exact_key, exp)
    _cache_put(db, generic_key, exp, overwrite=False)
    db.commit()
    return Response(status_code=204)


@router.post("/nuance", response_model=NuanceOut)
async def nuance(body: LookupIn, request: Request, db: Session = Depends(get_db)):
    """On-demand grammar breakdown, register-tagged synonyms and learner traps (cached)."""
    s = get_settings(db)
    src, tgt = _langs(db, s, body.book_id)
    text = " ".join(body.text.split())
    text_norm = normalize(text)
    if not text_norm:
        raise HTTPException(422, "Nothing to look up.")
    key = "nuance|" + _keys(src, tgt, text_norm, body.sentence)[0]
    row = db.scalar(select(LookupCache).where(LookupCache.key == key))
    if row is not None:
        nu = Nuance(**json.loads(row.payload))
    else:
        provider = request.app.state.provider_factory(s, request.app.state.secrets)
        try:
            nu = await provider.nuance(text, body.sentence, src, tgt)
        except AIError as e:
            raise HTTPException(502, str(e)) from e
        db.add(LookupCache(key=key, payload=json.dumps(nu.__dict__, ensure_ascii=False)))
        db.commit()
    return NuanceOut(text=text, **nu.__dict__)  # pyright: ignore[reportArgumentType]
