from datetime import UTC, datetime

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, deferred, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Book(Base):
    __tablename__ = "books"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(500))
    author: Mapped[str] = mapped_column(String(300), default="")
    format: Mapped[str] = mapped_column(String(10))
    chapters_json: Mapped[str] = deferred(mapped_column(Text, default=""))  # legacy, migrated
    language: Mapped[str] = mapped_column(String(10), default="")
    target_language: Mapped[str] = mapped_column(String(10), default="")
    cover_path: Mapped[str] = mapped_column(String(500), default="")
    source: Mapped[str] = mapped_column(String(30), default="upload")
    external_id: Mapped[str] = mapped_column(String(200), default="", index=True)
    chapter_count: Mapped[int] = mapped_column(Integer, default=0)
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    progress_chapter: Mapped[int] = mapped_column(Integer, default=0)
    progress_fraction: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_opened_at: Mapped[datetime | None] = mapped_column(default=None)

    @property
    def has_cover(self) -> bool:
        return bool(self.cover_path)


class Chapter(Base):
    __tablename__ = "chapters"
    __table_args__ = (UniqueConstraint("book_id", "chapter_index"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    chapter_index: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(500), default="")
    content_blocks_json: Mapped[str] = mapped_column(Text, default="[]")


class Word(Base):
    __tablename__ = "words"
    __table_args__ = (UniqueConstraint("lemma", "lang"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lemma: Mapped[str] = mapped_column(String(300), index=True)
    lang: Mapped[str] = mapped_column(String(10))
    forms_json: Mapped[str] = mapped_column(Text, default="[]")
    is_phrase: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="learning")
    translation: Mapped[str] = mapped_column(Text, default="")
    explanation: Mapped[str] = mapped_column(Text, default="")
    pos: Mapped[str] = mapped_column(String(50), default="")
    ipa: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
    # spaced repetition
    due_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    interval_days: Mapped[float] = mapped_column(Float, default=0.0)
    ease: Mapped[float] = mapped_column(Float, default=2.5)
    reps: Mapped[int] = mapped_column(Integer, default=0)

    contexts: Mapped[list["Context"]] = relationship(
        back_populates="word",
        cascade="all, delete-orphan",
        order_by="Context.created_at.desc()",
    )


class Context(Base):
    __tablename__ = "contexts"
    __table_args__ = (UniqueConstraint("word_id", "sentence"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    word_id: Mapped[int] = mapped_column(ForeignKey("words.id", ondelete="CASCADE"), index=True)
    sentence: Mapped[str] = mapped_column(Text)
    book_id: Mapped[int | None] = mapped_column(
        ForeignKey("books.id", ondelete="SET NULL"), default=None
    )
    book_title: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    word: Mapped[Word] = relationship(back_populates="contexts")


class LookupCache(Base):
    __tablename__ = "lookup_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(600), unique=True, index=True)
    payload: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
