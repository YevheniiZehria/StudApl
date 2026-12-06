from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..ai import AIError
from ..db import get_db
from ..settings_store import get_settings, update_settings

router = APIRouter(prefix="/settings", tags=["settings"])


class SecretsIn(BaseModel):
    gemini_api_key: str | None = None
    openai_api_key: str | None = None


def _with_flags(request: Request, s: dict[str, str]) -> dict[str, object]:
    secrets = request.app.state.secrets
    return {
        **s,
        "has_gemini_key": bool(secrets.get("gemini_api_key")),
        "has_openai_key": bool(secrets.get("openai_api_key")),
    }


@router.get("")
def read(request: Request, db: Session = Depends(get_db)):
    return _with_flags(request, get_settings(db))


@router.put("")
def write(values: dict[str, str | int | float], request: Request, db: Session = Depends(get_db)):
    return _with_flags(request, update_settings(db, {k: str(v) for k, v in values.items()}))


@router.post("/secrets", status_code=204)
def set_secrets(body: SecretsIn, request: Request):
    """API keys live only in memory; Electron stores them encrypted and pushes them here."""
    for k, v in body.model_dump(exclude_none=True).items():
        request.app.state.secrets[k] = v.strip()


@router.post("/test")
async def test_provider(request: Request, db: Session = Depends(get_db)):
    s = get_settings(db)
    provider = request.app.state.provider_factory(s, request.app.state.secrets)
    try:
        exp = await provider.explain(
            "break the ice", "He told a joke to break the ice.", s["src_lang"], s["tgt_lang"]
        )
    except AIError as e:
        raise HTTPException(502, str(e)) from e
    return {"ok": True, "translation": exp.translation}
