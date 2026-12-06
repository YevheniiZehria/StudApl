import json
from collections.abc import Iterator
from pathlib import Path

from fastapi import Request
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from .models import Base


def make_engine(db_path: Path) -> Engine:
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}", connect_args={"check_same_thread": False}
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _record):  # pyright: ignore[reportUnusedFunction]
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(engine)
    migrate(engine)
    return engine


NEW_BOOK_COLUMNS = {
    "language": "VARCHAR(10) NOT NULL DEFAULT ''",
    "target_language": "VARCHAR(10) NOT NULL DEFAULT ''",
    "cover_path": "VARCHAR(500) NOT NULL DEFAULT ''",
    "source": "VARCHAR(30) NOT NULL DEFAULT 'upload'",
    "external_id": "VARCHAR(200) NOT NULL DEFAULT ''",
}


def migrate(engine: Engine) -> None:
    """Idempotent upgrade of databases created by older versions."""
    with engine.begin() as conn:
        cols = {r[1] for r in conn.execute(text("PRAGMA table_info(books)"))}
        for name, ddl in NEW_BOOK_COLUMNS.items():
            if name not in cols:
                conn.execute(text(f"ALTER TABLE books ADD COLUMN {name} {ddl}"))
        # Move legacy chapters_json ([{title, paragraphs}]) into the chapters table.
        rows = conn.execute(
            text(
                "SELECT id, chapters_json FROM books WHERE chapters_json IS NOT NULL "
                "AND chapters_json != ''"
            )
        ).all()
        for book_id, raw in rows:
            for i, ch in enumerate(json.loads(raw)):
                blocks = [{"type": "p", "text": p} for p in ch.get("paragraphs", [])]
                conn.execute(
                    text(
                        "INSERT OR IGNORE INTO chapters (book_id, chapter_index, title, "
                        "content_blocks_json) VALUES (:b, :i, :t, :c)"
                    ),
                    {
                        "b": book_id,
                        "i": i,
                        "t": ch.get("title", ""),
                        "c": json.dumps(blocks, ensure_ascii=False),
                    },
                )
            conn.execute(text("UPDATE books SET chapters_json = '' WHERE id = :b"), {"b": book_id})


def make_sessionmaker(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


def get_db(request: Request) -> Iterator[Session]:
    db: Session = request.app.state.SessionLocal()
    try:
        yield db
    finally:
        db.close()
