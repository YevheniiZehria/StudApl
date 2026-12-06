from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Setting

DEFAULTS: dict[str, str] = {
    "provider": "gemini",
    "gemini_model": "gemini-flash-latest",
    "openai_model": "gpt-4o-mini",
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "llama3.1",
    "src_lang": "en",
    "tgt_lang": "ro",
    "theme": "light",
    "font_family": "serif",
    "font_size": "20",
    "line_height": "1.7",
    "margin": "64",
    "layout": "auto",
}


def get_settings(db: Session) -> dict[str, str]:
    out = dict(DEFAULTS)
    out.update({s.key: s.value for s in db.scalars(select(Setting))})
    return out


def update_settings(db: Session, values: dict[str, str]) -> dict[str, str]:
    for k, v in values.items():
        if k not in DEFAULTS:
            continue
        row = db.get(Setting, k)
        if row:
            row.value = str(v)
        else:
            db.add(Setting(key=k, value=str(v)))
    db.commit()
    return get_settings(db)
