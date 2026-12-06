"""Background download → parse → save pipeline for books found online."""

import asyncio
import logging
import re
import urllib.parse
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..library_service import save_parsed
from ..models import Book
from ..parsers.base import ParseError, UnsupportedFormat
from ..parsers.document_router import parse
from ..settings_store import get_settings

log = logging.getLogger(__name__)

MAX_BYTES = 200 * 1024 * 1024
MAX_COVER_BYTES = 5 * 1024 * 1024
RETRIES = 3
JobStatus = Literal["queued", "downloading", "parsing", "installed", "error"]
TERMINAL = ("installed", "error")


class InstallIn(BaseModel):
    source: str = Field(max_length=30)
    external_id: str = Field(max_length=200)
    title: str = Field(default="", max_length=500)
    authors: list[str] = []
    language: str = Field(default="", max_length=10)
    cover_url: str = ""
    download_url: str
    preferred_format: str = ""
    downloads: dict[str, str] = {}


@dataclass
class Job:
    id: str
    status: JobStatus = "queued"
    progress: float = 0.0
    bytes: int = 0
    total: int | None = None
    book_id: int | None = None
    error: str | None = None
    version: int = 0
    key: tuple[str, str] = ("", "")
    changed: asyncio.Event = field(default_factory=asyncio.Event, repr=False)

    def update(self, **kw: Any) -> None:
        for k, v in kw.items():
            setattr(self, k, v)
        self.version += 1
        self.changed.set()

    def public(self) -> dict[str, Any]:
        # Not dataclasses.asdict(): it deep-copies `changed`, whose waiters (an SSE stream
        # waiting for updates) hold un-copyable asyncio internals and crash the request.
        return {f: getattr(self, f) for f in PUBLIC_FIELDS}


PUBLIC_FIELDS = ("id", "status", "progress", "bytes", "total", "book_id", "error", "version")


class DownloadError(Exception):
    pass


def find_installed(db: Session, source: str, external_id: str) -> Book | None:
    return db.scalar(
        select(Book).where(Book.source == source, Book.external_id == external_id).limit(1)
    )


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s)[:80] or "book"


# Some mirrors (Gutenberg in particular) reject non-browser clients.
DOWNLOAD_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/epub+zip,application/octet-stream,*/*",
}
BINARY_FORMATS = ("epub", "pdf", "docx")


def _host(url: str) -> str:
    return httpx.URL(url).host or url


def describe_error(e: BaseException, url: str = "") -> str:
    """Human-readable reason; httpx exceptions often have an empty str()."""
    host = f" ({_host(url)})" if url else ""
    if isinstance(e, httpx.TimeoutException):
        return f"Timed out{host}"
    if isinstance(e, httpx.HTTPStatusError):
        return f"HTTP {e.response.status_code}{host}"
    if isinstance(e, httpx.TransportError):
        return f"Connection failed{host}: {type(e).__name__}{f': {e}' if str(e) else ''}"
    msg = str(e)
    return msg if msg else type(e).__name__


class FatalHTTP(Exception):
    """4xx response: not worth retrying the same URL."""

    def __init__(self, status: int, url: str):
        super().__init__(f"HTTP {status} ({_host(url)})")


async def _download(
    client: httpx.AsyncClient, url: str, dest: Path, job: Job | None, backoff: float
) -> None:
    part = dest.with_suffix(dest.suffix + ".part")
    last = ""
    for attempt in range(RETRIES):
        try:
            async with client.stream("GET", url, headers=DOWNLOAD_HEADERS) as r:
                if r.status_code >= 500 or r.status_code == 429:
                    raise DownloadError(f"HTTP {r.status_code} ({_host(url)})")
                if r.status_code >= 400:
                    raise FatalHTTP(r.status_code, url)
                total = int(r.headers.get("content-length") or 0) or None
                if total and total > MAX_BYTES:
                    raise DownloadError("File is too large (over 200 MB).")
                got = 0
                with part.open("wb") as f:
                    async for chunk in r.aiter_bytes(64 * 1024):
                        got += len(chunk)
                        if got > MAX_BYTES:
                            raise DownloadError("File is too large (over 200 MB).")
                        f.write(chunk)
                        if job:
                            job.update(bytes=got, total=total, progress=got / total if total else 0)
            part.replace(dest)
            return
        except FatalHTTP as e:
            part.unlink(missing_ok=True)
            raise DownloadError(str(e)) from e
        except (httpx.TransportError, DownloadError) as e:
            part.unlink(missing_ok=True)
            last = describe_error(e, url)
            if "too large" in last:
                raise DownloadError(last) from e
            log.info("download attempt %d of %s failed: %s", attempt + 1, url, last)
            if attempt + 1 < RETRIES:
                await asyncio.sleep(backoff * 2**attempt)
    raise DownloadError(f"{last} after {RETRIES} attempts")


async def _cover(client: httpx.AsyncClient, url: str) -> tuple[bytes | None, str]:
    if not url:
        return None, "jpg"
    try:
        r = await client.get(url, headers={"User-Agent": DOWNLOAD_HEADERS["User-Agent"]})
        r.raise_for_status()
        if len(r.content) > MAX_COVER_BYTES:
            return None, "jpg"
        ctype = r.headers.get("content-type", "")
        ext = "png" if "png" in ctype else "webp" if "webp" in ctype else "jpg"
        return r.content, ext
    except httpx.HTTPError as e:
        log.info("cover download failed: %s", describe_error(e, url))
        return None, "jpg"


def _fmt_of(url: str, downloads: dict[str, str]) -> str:
    for fmt, u in downloads.items():
        if u == url:
            return fmt
    low = url.lower()
    for fmt in ("epub", "txt", "html", "pdf", "fb2", "docx"):
        if f".{fmt}" in low or f"format={fmt}" in low:
            return fmt
    return "epub"


def candidate_urls(req: InstallIn) -> list[tuple[str, str]]:
    """(format, url) to try in order: preferred, default, other formats, mirror fallbacks."""
    out: list[tuple[str, str]] = []

    def add(fmt: str, url: str) -> None:
        if url and all(u != url for _, u in out):
            out.append((fmt, url))

    if req.preferred_format and req.downloads.get(req.preferred_format):
        add(req.preferred_format, req.downloads[req.preferred_format])
    add(_fmt_of(req.download_url, req.downloads), req.download_url)
    if req.source == "gutendex" and req.external_id.isdigit():
        n = req.external_id
        add("epub", f"https://www.gutenberg.org/ebooks/{n}.epub.noimages")
        add("epub", f"https://www.gutenberg.org/ebooks/{n}.epub.images")
        add("epub", f"https://www.gutenberg.org/cache/epub/{n}/pg{n}.epub")
    for fmt in ("epub", "pdf", "txt", "html"):
        if fmt in req.downloads:
            add(fmt, req.downloads[fmt])
    if req.source == "gutendex" and req.external_id.isdigit():
        add("txt", f"https://www.gutenberg.org/ebooks/{req.external_id}.txt.utf-8")
    return out


ARCHIVE_DOWNLOAD = "https://archive.org/download/"
ARCHIVE_FORMATS = (("epub", (".epub",)), ("pdf", (".pdf",)), ("txt", ("_djvu.txt",)))


async def resolve_archive_files(client: httpx.AsyncClient, ident: str) -> list[tuple[str, str]]:
    """Real download URLs of an Archive.org item (file names rarely equal the identifier)."""
    try:
        r = await client.get(f"https://archive.org/metadata/{ident}")
        r.raise_for_status()
        data = r.json()
    except (httpx.HTTPError, ValueError) as e:
        log.info("archive metadata for %s failed: %s", ident, describe_error(e))
        return []
    meta = data.get("metadata") or {}
    if str(meta.get("access-restricted-item", "")).lower() == "true":
        raise DownloadError(
            "This is an Archive.org lending-library book (borrow only); it can't be downloaded."
        )
    names = [f.get("name", "") for f in data.get("files") or [] if f.get("name")]
    out: list[tuple[str, str]] = []
    for fmt, suffixes in ARCHIVE_FORMATS:
        for name in names:
            if name.lower().endswith(suffixes) and not name.lower().endswith("_encrypted.pdf"):
                out.append((fmt, ARCHIVE_DOWNLOAD + ident + "/" + urllib.parse.quote(name)))
                break
    return out


def archive_identifier(req: InstallIn) -> str | None:
    if req.source in ("archiveorg", "openlibrary"):
        return req.external_id
    if req.download_url.startswith(ARCHIVE_DOWNLOAD):
        return req.download_url[len(ARCHIVE_DOWNLOAD) :].split("/", 1)[0]
    return None


async def gutenberg_is_audio(client: httpx.AsyncClient, ebook_id: str) -> bool:
    try:
        r = await client.get(f"https://www.gutenberg.org/ebooks/{ebook_id}.opds")
        return r.is_success and "Category: Sound" in r.text
    except httpx.HTTPError:
        return False


def _looks_like_web_page(data: bytes) -> bool:
    head = data[:512].lstrip().lower()
    return head.startswith((b"<!doctype html", b"<html"))


async def run_install(
    req: InstallIn,
    job: Job,
    *,
    client: httpx.AsyncClient,
    session_factory: sessionmaker[Session],
    books_dir: Path,
    covers_dir: Path,
    backoff: float = 0.5,
) -> None:
    try:
        with session_factory() as db:
            existing = find_installed(db, req.source, req.external_id)
            if existing:
                job.update(status="installed", progress=1.0, book_id=existing.id)
                return

        books_dir.mkdir(parents=True, exist_ok=True)
        job.update(status="downloading")
        cover_task = asyncio.create_task(_cover(client, req.cover_url))

        candidates = candidate_urls(req)
        if ident := archive_identifier(req):
            resolved = await resolve_archive_files(client, ident)
            known = {u for _, u in resolved}
            candidates = resolved + [c for c in candidates if c[1] not in known]
        if not candidates:
            raise DownloadError("This book has no download link.")
        doc = None
        errors: list[str] = []
        for fmt, url in candidates:
            dest = books_dir / f"{_safe(req.source)}_{_safe(req.external_id)}.{fmt}"
            try:
                job.update(status="downloading", progress=0.0, bytes=0, total=None)
                await _download(client, url, dest, job, backoff)
                data = await asyncio.to_thread(dest.read_bytes)
                if fmt in BINARY_FORMATS and _looks_like_web_page(data):
                    raise DownloadError(f"Got a web page instead of a {fmt.upper()} file")
                job.update(status="parsing", progress=1.0)
                doc = await asyncio.to_thread(parse, data, f"{req.title or 'book'}.{fmt}")
                break
            except (DownloadError, UnsupportedFormat, ParseError) as e:
                msg = describe_error(e, url)
                log.info("install %s:%s via %s failed: %s", req.source, req.external_id, url, msg)
                errors.append(msg)
                dest.unlink(missing_ok=True)
        cover, cover_ext = await cover_task
        is_pg = doc is None and req.source == "gutendex" and req.external_id.isdigit()
        if is_pg and await gutenberg_is_audio(client, req.external_id):
            raise DownloadError("This Project Gutenberg entry is an audiobook (no text to read).")
        if doc is None:
            if len(errors) == 1:
                raise DownloadError(errors[0])
            raise DownloadError(
                f"All {len(errors)} download links failed. Last error: {errors[-1]}"
            )

        with session_factory() as db:
            existing = find_installed(db, req.source, req.external_id)  # double-click race
            if existing:
                job.update(status="installed", book_id=existing.id)
                return
            s = get_settings(db)
            book = save_parsed(
                db,
                doc,
                covers_dir=covers_dir,
                title=req.title or None,
                author=", ".join(req.authors) if req.authors else None,
                language=req.language or doc.language or s["src_lang"],
                target_language=s["tgt_lang"],
                source=req.source,
                external_id=req.external_id,
                cover=cover,
                cover_ext=cover_ext,
            )
            job.update(status="installed", book_id=book.id)
    except (DownloadError, UnsupportedFormat, ParseError) as e:
        job.update(status="error", error=describe_error(e))
    except Exception as e:  # never leave a job hanging
        log.exception("install failed")
        job.update(status="error", error=f"Install failed: {type(e).__name__}: {e}")


def new_job(key: tuple[str, str] = ("", "")) -> Job:
    return Job(id=uuid.uuid4().hex, key=key)
