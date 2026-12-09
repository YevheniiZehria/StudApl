from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Status = Literal["learning", "known"]


class Chapter(BaseModel):
    title: str
    paragraphs: list[str]


class BookTextIn(BaseModel):
    title: str
    author: str = ""
    format: str = "pdf"
    chapters: list[Chapter]


class BookOut(BaseModel):
    id: int
    title: str
    author: str
    format: str
    language: str = ""
    target_language: str = ""
    source: str = "upload"
    external_id: str = ""
    has_cover: bool = False
    chapter_count: int
    word_count: int
    progress_chapter: int
    progress_fraction: float
    created_at: datetime
    last_opened_at: datetime | None

    model_config = {"from_attributes": True}


class TocEntry(BaseModel):
    index: int
    title: str


class BookFull(BookOut):
    toc: list[TocEntry]


class ChapterOut(BaseModel):
    index: int
    title: str
    blocks: list[dict]


class BookPreview(BaseModel):
    upload_id: str
    title: str
    author: str
    language: str
    format: str
    chapter_count: int
    word_count: int


class BookConfirmIn(BaseModel):
    upload_id: str
    title: str = Field(min_length=1, max_length=500)
    author: str = Field(default="", max_length=300)
    language: str = Field(default="", max_length=10)
    target_language: str = Field(default="", max_length=10)


class ProgressIn(BaseModel):
    chapter: int = Field(ge=0)
    fraction: float = Field(ge=0, le=1)


class BookPatchIn(BaseModel):
    title: str | None = Field(default=None, max_length=500)
    author: str | None = Field(default=None, max_length=300)
    language: str | None = Field(default=None, max_length=10)
    target_language: str | None = Field(default=None, max_length=10)


class LookupIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    sentence: str = Field(default="", max_length=2000)
    book_id: int | None = None


class LookupOut(BaseModel):
    text: str
    lemma: str
    translation: str
    explanation: str
    pos: str
    ipa: str
    source: Literal["cache", "cache-generic", "ai", "vocab"]
    word_id: int | None = None
    status: Status | None = None
    forms: list[str] = []


class Synonym(BaseModel):
    word: str
    # "register" would shadow a BaseModel attribute; FastAPI serializes by alias.
    register_: str = Field(default="", alias="register")


class NuanceOut(BaseModel):
    text: str
    lemma: str
    pos: str
    grammar: str
    synonyms: list[Synonym]
    trap: str


class CoverageOut(BaseModel):
    coverage: int  # % of the book's word occurrences not marked new/learning
    saved: int  # distinct vocab words looked up in this book


class ContextOut(BaseModel):
    id: int
    sentence: str
    book_id: int | None
    book_title: str
    created_at: datetime

    model_config = {"from_attributes": True}


class WordOut(BaseModel):
    id: int
    lemma: str
    lang: str
    forms: list[str]
    is_phrase: bool
    status: Status
    translation: str
    explanation: str
    pos: str
    ipa: str
    created_at: datetime
    due_at: datetime
    reps: int
    contexts: list[ContextOut]


class StatusIn(BaseModel):
    status: Status


class ReviewIn(BaseModel):
    grade: Literal["again", "hard", "good", "known"]
