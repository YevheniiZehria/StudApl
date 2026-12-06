"""Search public-domain e-book catalogs in parallel and normalize the results."""

import asyncio
import logging
import re
import time
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any

import httpx
from pydantic import BaseModel

log = logging.getLogger(__name__)

GUTENDEX = "https://gutendex.com/books"
OPENLIBRARY = "https://openlibrary.org/search.json"
STANDARD_EBOOKS = "https://standardebooks.org/feeds/atom/new-releases"
GOOGLE_BOOKS = "https://www.googleapis.com/books/v1/volumes"
FEEDBOOKS = "https://catalog.feedbooks.com/publicdomain/browse/search.atom"
ARCHIVE_SEARCH = "https://archive.org/advancedsearch.php"
WS_EXPORT = "https://ws-export.wmcloud.org/"
WIKISOURCE_LANGS = {"en", "fr", "ro", "de", "es", "ru", "it", "pt", "pl", "uk"}
PAGE_SIZE = 20
USER_AGENT = "StudAplReader/0.1 (desktop e-book reader)"
SEARCH_TTL = 30 * 60
FEED_TTL = 24 * 60 * 60
CACHE_MAX = 200
OL_PAGE_SIZE = 20

# Gutendex/Standard Ebooks use ISO 639-1; Open Library uses MARC (639-2/B) codes.
OL_LANG = {
    "en": "eng", "fr": "fre", "de": "ger", "es": "spa", "ro": "rum", "ru": "rus", "it": "ita",
    "pt": "por", "nl": "dut", "pl": "pol", "uk": "ukr", "la": "lat", "el": "gre", "sv": "swe",
    "fi": "fin", "da": "dan", "no": "nor", "hu": "hun", "cs": "cze", "zh": "chi", "ja": "jpn",
}  # fmt: skip
OL_LANG_REV = {v: k for k, v in OL_LANG.items()}

# Higher wins when two sources return the same book.
SOURCE_PRIORITY = {
    "standardebooks": 6,
    "gutendex": 5,
    "feedbooks": 4,
    "googlebooks": 3,
    "wikisource": 2,
    "archiveorg": 1,
    "openlibrary": 0,
}
SOURCES = list(SOURCE_PRIORITY)
# Sources whose failure is not worth a banner (enrichment only).
# Optional sources: when searching "all sources" their failures/skips stay silent;
# they are reported only when the user picks that source explicitly.
QUIET_SOURCES = {"standardebooks", "feedbooks", "wikisource"}
GUTENBERG_OPDS = "https://www.gutenberg.org/ebooks/search.opds/"
GUTENBERG_PAGE = 25
SOURCE_TIMEOUT = 15.0  # one slow catalog must not stall the whole search
GUTENDEX_TIMEOUT = 7.0  # then fall back to gutenberg.org within the source budget


class SourceSkipped(Exception):
    """A source was not queried for a reason worth telling the user (e.g. bad API key)."""


FORMAT_PREF = ["epub", "txt", "html"]


class DiscoverResult(BaseModel):
    external_id: str
    source: str
    title: str
    authors: list[str]
    language: str
    cover_url: str
    summary: str
    available_formats: list[str]
    download_url: str
    downloads: dict[str, str] = {}  # format -> url


class SearchPage(BaseModel):
    results: list[DiscoverResult]
    page: int
    has_more: bool
    errors: list[str] = []
    warnings: list[str] = []


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = s.split(":")[0].split(";")[0]
    s = re.sub(r"^(the|a|an|le|la|les|der|die|das|el|los)\s+", "", s.strip())
    return re.sub(r"[^a-z0-9]+", "", s)


def dedupe_key(r: DiscoverResult) -> str:
    author = ""
    if r.authors:
        a = r.authors[0]
        # "Austen, Jane" and "Jane Austen" → "austen"
        surname = a.split(",")[0] if "," in a else (a.split() or [""])[-1]
        author = _norm(surname)
    return f"{_norm(r.title)}|{author}"


def _pick(downloads: dict[str, str]) -> str:
    return next((downloads[f] for f in FORMAT_PREF if f in downloads), "")


def normalize_gutendex(item: dict[str, Any]) -> DiscoverResult | None:
    if item.get("media_type") not in (None, "Text"):
        return None  # audiobooks ("Sound"), images, data sets: nothing to read
    formats: dict[str, str] = item.get("formats") or {}
    downloads: dict[str, str] = {}
    for mime, url in formats.items():
        if url.endswith(".zip"):
            continue
        if mime.startswith("application/epub+zip"):
            # Prefer the EPUB3 build with images when several exist.
            if "epub" not in downloads or "epub3" in url:
                downloads["epub"] = url
        elif mime.startswith("text/plain"):
            downloads.setdefault("txt", url)
        elif mime.startswith("text/html"):
            downloads.setdefault("html", url)
    if not downloads:
        return None
    authors = [a.get("name", "") for a in item.get("authors") or [] if a.get("name")]
    langs = item.get("languages") or []
    summaries = item.get("summaries") or []
    return DiscoverResult(
        external_id=str(item["id"]),
        source="gutendex",
        title=item.get("title") or "Untitled",
        authors=authors,
        language=langs[0] if langs else "",
        cover_url=formats.get("image/jpeg", ""),
        summary=(summaries[0] if summaries else "")[:600],
        available_formats=[f for f in FORMAT_PREF if f in downloads],
        download_url=_pick(downloads),
        downloads=downloads,
    )


def normalize_openlibrary(doc: dict[str, Any], lang: str = "") -> DiscoverResult | None:
    ia = doc.get("ia") or []
    public = doc.get("public_scan_b") or doc.get("ebook_access") == "public"
    if not ia or not public:
        return None
    ident = ia[0]
    downloads = {
        "epub": f"https://archive.org/download/{ident}/{ident}.epub",
        "txt": f"https://archive.org/download/{ident}/{ident}_djvu.txt",
    }
    langs: list[str] = [str(OL_LANG_REV.get(c, c)) for c in doc.get("language") or []]
    first = doc.get("first_sentence") or []
    cover = doc.get("cover_i")
    return DiscoverResult(
        external_id=ident,
        source="openlibrary",
        title=doc.get("title") or "Untitled",
        authors=list(doc.get("author_name") or []),
        language=lang if lang and lang in langs else (langs[0] if langs else ""),
        cover_url=f"https://covers.openlibrary.org/b/id/{cover}-M.jpg" if cover else "",
        summary=(first[0] if isinstance(first, list) and first else str(first or ""))[:600],
        available_formats=["epub", "txt"],
        download_url=downloads["epub"],
        downloads=downloads,
    )


ATOM = "{http://www.w3.org/2005/Atom}"


DC_LANG = ("{http://purl.org/dc/terms/}language", "{http://purl.org/dc/elements/1.1/}language")
OPDS_IMAGE = ("http://opds-spec.org/image", "http://opds-spec.org/cover")


def normalize_standard_ebooks(xml: str) -> list[DiscoverResult]:
    return parse_opds_entries(xml, "standardebooks", default_lang="en")


def parse_opds_entries(xml: str, source: str, default_lang: str = "") -> list[DiscoverResult]:
    """Atom / OPDS acquisition feed → results (needs an EPUB acquisition link)."""
    out: list[DiscoverResult] = []
    root = ET.fromstring(xml)
    for e in root.iter(f"{ATOM}entry"):
        downloads: dict[str, str] = {}
        cover = ""
        thumb = ""
        for link in e.iter(f"{ATOM}link"):
            href, typ, rel = link.get("href", ""), link.get("type", ""), link.get("rel", "")
            if typ.startswith("application/epub+zip") and "epub" not in downloads:
                downloads["epub"] = href
            elif rel in OPDS_IMAGE and not cover:
                cover = href
            elif typ.startswith("image/") and not thumb:
                thumb = href
        cover = cover or thumb
        if not downloads:
            continue
        ident = (e.findtext(f"{ATOM}id") or "").rstrip("/")
        lang = next((e.findtext(t) for t in DC_LANG if e.findtext(t)), "") or default_lang
        if "/ebooks/" in ident:
            ext_id = ident.rsplit("/ebooks/", 1)[-1]
        else:
            ext_id = ident.rsplit("/", 1)[-1] or ident
        out.append(
            DiscoverResult(
                external_id=ext_id,
                source=source,
                title=(e.findtext(f"{ATOM}title") or "Untitled").strip(),
                authors=[
                    (a.findtext(f"{ATOM}name") or "").strip() for a in e.iter(f"{ATOM}author")
                ],
                language=(lang or "").strip().lower()[:2],
                cover_url=cover,
                summary=(
                    e.findtext(f"{ATOM}summary") or e.findtext(f"{ATOM}content") or ""
                ).strip()[:600],
                available_formats=["epub"],
                download_url=downloads["epub"],
                downloads=downloads,
            )
        )
    return out


GUTENBERG_ID = re.compile(r"/ebooks/(\d+)")


def normalize_gutenberg_opds(xml: str, lang: str = "") -> tuple[list[DiscoverResult], bool]:
    """gutenberg.org OPDS search page → results (ids compatible with Gutendex)."""
    root = ET.fromstring(xml)
    out: list[DiscoverResult] = []
    for e in root.iter(f"{ATOM}entry"):
        m = GUTENBERG_ID.search(e.findtext(f"{ATOM}id") or "")
        if not m:
            continue  # "Subjects" / "Authors" navigation entries
        n = m.group(1)
        downloads = {
            "epub": f"https://www.gutenberg.org/ebooks/{n}.epub3.images",
            "txt": f"https://www.gutenberg.org/ebooks/{n}.txt.utf-8",
        }
        author = (e.findtext(f"{ATOM}content") or "").strip()
        out.append(
            DiscoverResult(
                external_id=n,
                source="gutendex",
                title=(e.findtext(f"{ATOM}title") or "Untitled").strip(),
                authors=[author] if author else [],
                language=lang,
                cover_url=f"https://www.gutenberg.org/cache/epub/{n}/pg{n}.cover.medium.jpg",
                summary="",
                available_formats=["epub", "txt"],
                download_url=downloads["epub"],
                downloads=downloads,
            )
        )
    has_next = any(link.get("rel") == "next" for link in root.iter(f"{ATOM}link"))
    return out, has_next


def _archive_escape(q: str) -> str:
    """Plain words for a Lucene sub-query (drops operators/quotes users may type)."""
    words = re.findall(r"[\w'-]+", q, flags=re.UNICODE)
    return " ".join(w for w in words if w.upper() not in ("AND", "OR", "NOT")) or '""'


STOPWORDS = {"the", "a", "an", "of", "and", "le", "la", "les", "de", "der", "die", "das", "el"}
# Catalogs that also index periodicals / admin records: drop results that don't match at all.
NOISY_SOURCES = {"archiveorg", "openlibrary", "wikisource"}


def _words(s: str) -> list[str]:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", s)


def relevance(r: DiscoverResult, q: str) -> float:
    """Higher = better match of the query against title and authors."""
    qw = [w for w in _words(q) if w not in STOPWORDS] or _words(q)
    if not qw:
        return 0.0
    title = _words(r.title)
    tset, aset = set(title), set(_words(" ".join(r.authors)))
    title_hits = sum(w in tset for w in qw) / len(qw)
    author_hits = sum(w in aset for w in qw) / len(qw)
    score = 3 * title_hits + 2 * author_hits
    core = [w for w in title if w not in STOPWORDS]
    if core == qw:
        score += 4  # exact title
    elif title_hits == 1 and len(core) <= len(qw) + 3:
        score += 2  # all words in a short title
    if not r.authors:
        score -= 1  # periodicals, catalogs, admin records
    return score + SOURCE_PRIORITY.get(r.source, 0) * 0.05


def normalize_googlebooks(item: dict[str, Any]) -> DiscoverResult | None:
    info = item.get("volumeInfo") or {}
    access = item.get("accessInfo") or {}
    downloads: dict[str, str] = {}
    for fmt in ("epub", "pdf"):
        link = (access.get(fmt) or {}).get("downloadLink")
        if link:
            downloads[fmt] = link
    if not downloads:
        return None
    images = info.get("imageLinks") or {}
    cover = images.get("thumbnail") or images.get("smallThumbnail") or ""
    if cover:
        cover = cover.replace("http://", "https://").replace("&edge=curl", "")
        cover = re.sub(r"zoom=\d", "zoom=2", cover)
    return DiscoverResult(
        external_id=str(item.get("id", "")),
        source="googlebooks",
        title=info.get("title") or "Untitled",
        authors=list(info.get("authors") or []),
        language=(info.get("language") or "")[:2],
        cover_url=cover,
        summary=re.sub(r"<[^>]+>", "", info.get("description") or "")[:600],
        available_formats=[f for f in ("epub", "pdf") if f in downloads],
        download_url=downloads.get("epub") or downloads["pdf"],
        downloads=downloads,
    )


def ws_export_url(lang: str, title: str) -> str:
    query = urllib.parse.urlencode({"format": "epub", "lang": lang, "page": title})
    return f"{WS_EXPORT}?{query}"


def normalize_wikisource(hit: dict[str, Any], lang: str) -> DiscoverResult:
    title = hit.get("title") or "Untitled"
    snippet = re.sub(r"<[^>]+>", "", hit.get("snippet") or "")
    url = ws_export_url(lang, title)
    return DiscoverResult(
        external_id=f"{lang}:{title}",
        source="wikisource",
        title=title,
        authors=[],
        language=lang,
        cover_url="",
        summary=snippet[:600],
        available_formats=["epub"],
        download_url=url,
        downloads={"epub": url},
    )


def _first(v: Any) -> str:
    if isinstance(v, list):
        return str(v[0]) if v else ""
    return str(v or "")


def normalize_archiveorg(doc: dict[str, Any]) -> DiscoverResult | None:
    ident = doc.get("identifier")
    if not ident:
        return None
    creator = doc.get("creator") or []
    authors = [str(c) for c in (creator if isinstance(creator, list) else [creator])]
    lang = _first(doc.get("language")).lower()
    url = f"https://archive.org/download/{ident}/{ident}.epub"
    return DiscoverResult(
        external_id=ident,
        source="archiveorg",
        title=_first(doc.get("title")) or "Untitled",
        authors=authors,
        language=OL_LANG_REV.get(lang, lang)[:2] if lang else "",
        cover_url=f"https://archive.org/services/img/{ident}",
        summary="",
        available_formats=["epub"],
        download_url=url,
        downloads={"epub": url},
    )


class DiscoveryService:
    def __init__(
        self,
        client: httpx.AsyncClient,
        google_key: str | None = None,
        contact: str | None = None,
    ):
        self.client = client
        self.google_key = google_key
        # Wikimedia's User-Agent policy requires contact info (URL or e-mail).
        self.contact = (contact or "").strip()
        self._cache: dict[str, tuple[float, Any]] = {}

    def _cache_get(self, key: str) -> Any:
        hit = self._cache.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        self._cache.pop(key, None)
        return None

    def _cache_put(self, key: str, value: Any, ttl: float) -> None:
        if len(self._cache) >= CACHE_MAX:
            oldest = min(self._cache, key=lambda k: self._cache[k][0])
            self._cache.pop(oldest, None)
        self._cache[key] = (time.monotonic() + ttl, value)

    async def _json(self, url: str, params: dict[str, Any]) -> Any:
        r = await self.client.get(url, params=params)
        r.raise_for_status()
        return r.json()

    async def search_gutendex(
        self, q: str, lang: str, page: int
    ) -> tuple[list[DiscoverResult], bool]:
        params: dict[str, Any] = {"page": page}
        if q:
            params["search"] = q
        if lang:
            params["languages"] = lang
        try:
            data = await asyncio.wait_for(self._json(GUTENDEX, params), GUTENDEX_TIMEOUT)
        except (httpx.HTTPError, TimeoutError) as e:
            # Gutendex is a third-party mirror that is often overloaded (503 / timeouts);
            # fall back to Project Gutenberg's own OPDS search.
            log.info("gutendex unavailable (%r), using gutenberg.org OPDS", e)
            return await self.search_gutenberg_opds(q, lang, page)
        items = [normalize_gutendex(i) for i in data.get("results") or []]
        return [i for i in items if i], bool(data.get("next"))

    async def search_gutenberg_opds(
        self, q: str, lang: str, page: int
    ) -> tuple[list[DiscoverResult], bool]:
        query = f"{q} l.{lang}".strip() if lang else q
        params: dict[str, Any] = {"start_index": (page - 1) * GUTENBERG_PAGE + 1}
        if query:
            params["query"] = query
        else:
            params["sort_order"] = "downloads"
        r = await self.client.get(GUTENBERG_OPDS, params=params)
        r.raise_for_status()
        return normalize_gutenberg_opds(r.text, lang)

    async def search_openlibrary(
        self, q: str, lang: str, page: int
    ) -> tuple[list[DiscoverResult], bool]:
        if not q:
            return [], False
        params: dict[str, Any] = {
            "q": q,
            "page": page,
            "limit": OL_PAGE_SIZE,
            "has_fulltext": "true",
            "fields": "key,title,author_name,language,cover_i,ia,public_scan_b,ebook_access,"
            "first_sentence",
        }
        if lang:
            params["language"] = OL_LANG.get(lang, lang)
        data = await self._json(OPENLIBRARY, params)
        docs = data.get("docs") or []
        items = [normalize_openlibrary(d, lang) for d in docs]
        return [i for i in items if i], page * OL_PAGE_SIZE < int(data.get("numFound") or 0)

    async def search_standard_ebooks(
        self, q: str, lang: str, page: int
    ) -> tuple[list[DiscoverResult], bool]:
        if page > 1 or (lang and lang != "en"):
            return [], False
        feed = self._cache_get("se-feed")
        if feed is None:
            r = await self.client.get(STANDARD_EBOOKS)
            r.raise_for_status()
            feed = normalize_standard_ebooks(r.text)
            self._cache_put("se-feed", feed, FEED_TTL)
        if not q:
            return feed[:12], False
        words = [w for w in q.lower().split() if w]
        hay = lambda r: f"{r.title} {' '.join(r.authors)}".lower()  # noqa: E731
        return [r for r in feed if all(w in hay(r) for w in words)], False

    async def search_googlebooks(
        self, q: str, lang: str, page: int
    ) -> tuple[list[DiscoverResult], bool]:
        if not q:
            return [], False
        if not self.google_key:
            raise SourceSkipped("Google Books: no API key configured (GOOGLE_BOOKS_API_KEY)")
        params: dict[str, Any] = {
            "q": q,
            "filter": "free-ebooks",
            "maxResults": PAGE_SIZE,
            "startIndex": (page - 1) * PAGE_SIZE,
            "printType": "books",
            "key": self.google_key,
        }
        if lang:
            params["langRestrict"] = lang
        r = await self.client.get(GOOGLE_BOOKS, params=params)
        if r.status_code in (400, 401, 403):
            raise SourceSkipped(
                f"Google Books: API key rejected (HTTP {r.status_code}). Set a valid Books API "
                "key (it starts with 'AIza') as GOOGLE_BOOKS_API_KEY in backend/.env."
            )
        r.raise_for_status()
        data = r.json()
        items = [normalize_googlebooks(i) for i in data.get("items") or []]
        total = int(data.get("totalItems") or 0)
        return [i for i in items if i], page * PAGE_SIZE < total

    async def search_wikisource(
        self, q: str, lang: str, page: int
    ) -> tuple[list[DiscoverResult], bool]:
        if not q or (lang and lang not in WIKISOURCE_LANGS):
            return [], False
        wl = lang or "en"
        params: dict[str, Any] = {
            "action": "query",
            "list": "search",
            "srsearch": q,
            "srnamespace": 0,
            "srlimit": PAGE_SIZE,
            "sroffset": (page - 1) * PAGE_SIZE,
            "format": "json",
        }
        if not self.contact:
            raise SourceSkipped(
                "Wikisource: set DISCOVERY_CONTACT (a URL or e-mail) in backend/.env — "
                "Wikimedia requires contact info from API clients."
            )
        ua = f"StudAplReader/0.1 ({self.contact}) httpx/{httpx.__version__}"
        r = await self.client.get(
            f"https://{wl}.wikisource.org/w/api.php", params=params, headers={"User-Agent": ua}
        )
        r.raise_for_status()
        data = r.json()
        hits = (data.get("query") or {}).get("search") or []
        return [normalize_wikisource(h, wl) for h in hits], "continue" in data

    async def search_feedbooks(
        self, q: str, lang: str, page: int
    ) -> tuple[list[DiscoverResult], bool]:
        if not q:
            return [], False
        params: dict[str, Any] = {"query": q, "page": page}
        if lang:
            params["lang"] = lang
        r = await self.client.get(FEEDBOOKS, params=params)
        r.raise_for_status()
        items = parse_opds_entries(r.text, "feedbooks")
        if lang:
            items = [i for i in items if not i.language or i.language == lang]
        return items, len(items) >= PAGE_SIZE

    async def search_archiveorg(
        self, q: str, lang: str, page: int
    ) -> tuple[list[DiscoverResult], bool]:
        if not q:
            return [], False
        # Exclude lending-library scans: their EPUBs need an Archive.org loan (HTTP 401/403).
        terms = _archive_escape(q)
        query = (
            f"(title:({terms}) OR creator:({terms})) AND mediatype:texts AND format:(EPUB) "
            "AND NOT access-restricted-item:true"
        )
        if lang:
            query += f" AND language:({OL_LANG.get(lang, lang)} OR {lang})"
        params = httpx.QueryParams(
            [
                ("q", query),
                ("fl[]", "identifier"),
                ("fl[]", "title"),
                ("fl[]", "creator"),
                ("fl[]", "language"),
                ("rows", PAGE_SIZE),
                ("page", page),
                ("output", "json"),
            ]
        )
        r = await self.client.get(ARCHIVE_SEARCH, params=params)
        r.raise_for_status()
        resp = r.json().get("response") or {}
        items = [normalize_archiveorg(d) for d in resp.get("docs") or []]
        return [i for i in items if i], page * PAGE_SIZE < int(resp.get("numFound") or 0)

    async def search(
        self, q: str, lang: str = "", page: int = 1, sources: list[str] | None = None
    ) -> SearchPage:
        q, lang = q.strip(), lang.strip().lower()
        wanted = [x for x in (sources or SOURCES) if x in SOURCE_PRIORITY] or SOURCES
        key = f"{q.lower()}|{lang}|{page}|{','.join(sorted(wanted))}"
        cached = self._cache_get(key)
        if cached is not None:
            return cached

        all_sources = {
            "standardebooks": self.search_standard_ebooks,
            "gutendex": self.search_gutendex,
            "feedbooks": self.search_feedbooks,
            "googlebooks": self.search_googlebooks,
            "wikisource": self.search_wikisource,
            "archiveorg": self.search_archiveorg,
            "openlibrary": self.search_openlibrary,
        }
        sources_map = {k: v for k, v in all_sources.items() if k in wanted}
        outcomes = await asyncio.gather(
            *(asyncio.wait_for(fn(q, lang, page), SOURCE_TIMEOUT) for fn in sources_map.values()),
            return_exceptions=True,
        )
        merged: dict[str, DiscoverResult] = {}
        order: list[str] = []
        has_more = False
        errors: list[str] = []
        warnings: list[str] = []
        for name, outcome in zip(sources_map, outcomes, strict=True):
            quiet = name in QUIET_SOURCES and not sources
            if isinstance(outcome, SourceSkipped):
                if not quiet:
                    warnings.append(str(outcome))
                continue
            if isinstance(outcome, BaseException):
                log.warning("discover: %s failed: %r", name, outcome)
                if not quiet:
                    errors.append(name)
                continue
            items, more = outcome
            has_more |= more
            for r in items:
                k = dedupe_key(r)
                prev = merged.get(k)
                if prev is None:
                    merged[k] = r
                    order.append(k)
                elif SOURCE_PRIORITY[r.source] > SOURCE_PRIORITY[prev.source]:
                    merged[k] = r
        ranked = [merged[k] for k in order]
        if q:
            scored = [(relevance(r, q), i, r) for i, r in enumerate(ranked)]
            scored = [x for x in scored if x[0] > 1 or x[2].source not in NOISY_SOURCES]
            scored.sort(key=lambda x: (-x[0], x[1]))
            ranked = [r for _, _, r in scored]
        result = SearchPage(
            results=ranked,
            page=page,
            has_more=has_more,
            errors=errors,
            warnings=warnings,
        )
        if not errors:  # retry failed sources on the next search
            self._cache_put(key, result, SEARCH_TTL)
        return result


def make_client(transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(30.0, connect=10.0),  # Gutendex can be slow
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
        transport=transport,
    )
