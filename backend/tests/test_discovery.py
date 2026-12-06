import asyncio
import json
import sqlite3
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.discovery.book_discovery_service import (
    DiscoveryService,
    make_client,
    normalize_gutendex,
    normalize_openlibrary,
    normalize_standard_ebooks,
)
from app.main import create_app

from . import samples
from .conftest import TOKEN, FakeProvider

GUTENDEX_JSON = {
    "count": 2,
    "next": "https://gutendex.com/books/?page=2",
    "results": [
        {
            "id": 1342,
            "title": "Pride and Prejudice",
            "authors": [{"name": "Austen, Jane"}],
            "languages": ["en"],
            "summaries": ["A novel of manners."],
            "formats": {
                "application/epub+zip": "https://www.gutenberg.org/ebooks/1342.epub.noimages",
                "text/plain; charset=us-ascii": "https://www.gutenberg.org/ebooks/1342.txt.utf-8",
                "application/octet-stream": "https://x/1342.zip",
                "image/jpeg": "https://www.gutenberg.org/cache/1342.cover.medium.jpg",
            },
        },
        {"id": 9, "title": "Audio only", "authors": [], "languages": ["en"], "formats": {}},
    ],
}

OL_JSON = {
    "numFound": 45,
    "docs": [
        {
            "title": "Pride and Prejudice",
            "author_name": ["Jane Austen"],
            "language": ["eng"],
            "ia": ["prideprejudice00aust"],
            "public_scan_b": True,
            "cover_i": 123,
        },
        {
            "title": "Les Misérables",
            "author_name": ["Victor Hugo"],
            "language": ["fre", "eng"],
            "ia": ["lesmiserables01hugo"],
            "ebook_access": "public",
            "first_sentence": ["En 1815"],
        },
        {"title": "Lending only", "ia": ["x"], "public_scan_b": False},
    ],
}

SE_ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>https://standardebooks.org/ebooks/jane-austen/pride-and-prejudice</id>
    <title>Pride and Prejudice</title>
    <author><name>Jane Austen</name></author>
    <summary>Elizabeth Bennet…</summary>
    <link href="https://standardebooks.org/x.epub" type="application/epub+zip"/>
    <link href="https://standardebooks.org/cover.jpg" type="image/jpeg"/>
  </entry>
  <entry>
    <id>https://standardebooks.org/ebooks/h-g-wells/the-time-machine</id>
    <title>The Time Machine</title>
    <author><name>H. G. Wells</name></author>
    <link href="https://standardebooks.org/tm.epub" type="application/epub+zip"/>
  </entry>
</feed>"""


def test_normalize_gutendex():
    r = normalize_gutendex(GUTENDEX_JSON["results"][0])
    assert r is not None
    assert (r.external_id, r.source, r.language) == ("1342", "gutendex", "en")
    assert r.authors == ["Austen, Jane"] and r.summary == "A novel of manners."
    assert r.available_formats == ["epub", "txt"]
    assert r.download_url.endswith(".epub.noimages")
    assert r.cover_url.endswith("cover.medium.jpg")
    assert normalize_gutendex(GUTENDEX_JSON["results"][1]) is None


def test_normalize_openlibrary_and_se():
    r = normalize_openlibrary(OL_JSON["docs"][1], "fr")
    assert r is not None and r.language == "fr" and r.summary == "En 1815"
    assert (
        r.download_url
        == "https://archive.org/download/lesmiserables01hugo/lesmiserables01hugo.epub"
    )
    assert normalize_openlibrary(OL_JSON["docs"][2]) is None
    se = normalize_standard_ebooks(SE_ATOM)
    assert [s.external_id for s in se] == [
        "jane-austen/pride-and-prejudice",
        "h-g-wells/the-time-machine",
    ]
    assert se[0].cover_url.endswith("cover.jpg")


OLD3 = ["standardebooks", "gutendex", "openlibrary"]


def mock_transport(calls: list[str], fail: set[str] | None = None) -> httpx.MockTransport:
    fail = fail or set()

    def handler(req: httpx.Request) -> httpx.Response:
        host = req.url.host
        calls.append(host)
        if host in fail:
            return httpx.Response(503)
        if host == "gutendex.com":
            return httpx.Response(200, json=GUTENDEX_JSON)
        if host == "openlibrary.org":
            assert req.url.params.get("language") in (None, "eng")
            return httpx.Response(200, json=OL_JSON)
        if host == "standardebooks.org":
            return httpx.Response(200, text=SE_ATOM)
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_search_merges_dedupes_and_caches():
    calls: list[str] = []

    async def run():
        async with make_client(mock_transport(calls)) as client:
            svc = DiscoveryService(client)
            page = await svc.search("pride", "en", 1, OLD3)
            again = await svc.search("pride", "en", 1, OLD3)
            return page, again

    page, again = asyncio.run(run())
    titles = [(r.title, r.source) for r in page.results]
    # Same book from 3 sources → one entry, Standard Ebooks wins.
    assert titles.count(("Pride and Prejudice", "standardebooks")) == 1
    assert not any(t == "Pride and Prejudice" and s != "standardebooks" for t, s in titles)
    assert ("Les Misérables", "openlibrary") not in titles  # irrelevant to "pride": dropped
    assert ("The Time Machine", "standardebooks") not in titles  # filtered by query
    assert page.has_more and page.errors == []
    assert again == page and len(calls) == 3  # second search served from cache


def test_search_survives_failing_source():
    calls: list[str] = []

    async def run():
        async with make_client(mock_transport(calls, fail={"gutendex.com"})) as client:
            return await DiscoveryService(client).search("hugo", "", 1, OLD3)

    page = asyncio.run(run())
    assert page.errors == ["gutendex"]
    assert {r.source for r in page.results} == {"openlibrary"}
    assert "Les Misérables" in [r.title for r in page.results]


# ---------- install pipeline ----------


@pytest.fixture
def app_client(tmp_path: Path):
    epub_bytes = samples.make_epub(tmp_path, title="Online Book")
    state = {"epub_hits": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path == "/old/book.epub":
            return httpx.Response(302, headers={"location": "https://files.test/book.epub"})
        if path == "/book.epub":
            state["epub_hits"] += 1
            if state["epub_hits"] == 1:
                return httpx.Response(503)  # first attempt fails → retried
            return httpx.Response(200, content=epub_bytes)
        if path == "/cover.png":
            return httpx.Response(
                200, content=samples.PNG_1PX, headers={"content-type": "image/png"}
            )
        if path == "/missing.epub":
            return httpx.Response(404)
        return httpx.Response(404)

    app = create_app(tmp_path / "data", TOKEN)
    app.state.provider_factory = lambda s, sec: FakeProvider()
    app.state.http = make_client(httpx.MockTransport(handler))
    app.state.install_backoff = 0
    with TestClient(app, headers={"x-app-token": TOKEN}) as c:
        yield c, state


def wait_job(c: TestClient, job_id: str) -> dict:
    for _ in range(200):
        job = c.get(f"/discover/install/{job_id}").json()
        if job["status"] in ("installed", "error"):
            return job
        time.sleep(0.02)
    raise AssertionError("install did not finish")


INSTALL = {
    "source": "gutendex",
    "external_id": "42",
    "title": "Online Book",
    "authors": ["Jane Doe"],
    "language": "fr",
    "cover_url": "https://files.test/cover.png",
    "download_url": "https://files.test/old/book.epub",
}


def test_install_pipeline(app_client):
    c, state = app_client
    job_id = c.post("/discover/install", json=INSTALL).json()["job_id"]
    job = wait_job(c, job_id)
    assert job["status"] == "installed", job
    assert state["epub_hits"] == 2  # redirect followed, 503 retried

    book = c.get(f"/books/{job['book_id']}").json()
    assert book["title"] == "Online Book" and book["language"] == "fr"
    assert book["source"] == "gutendex" and book["has_cover"] is True
    assert [t["title"] for t in book["toc"]] == ["One", "Two"]
    assert c.get(f"/books/{book['id']}/cover").content == samples.PNG_1PX
    assert c.get(f"/books/{book['id']}/chapters/1").json()["blocks"][0]["text"] == "Two"
    assert c.get("/discover/installed", params={"ids": "gutendex:42,gutendex:1"}).json() == {
        "gutendex:42": book["id"]
    }

    # Installing again returns the existing book without downloading.
    job2 = wait_job(c, c.post("/discover/install", json=INSTALL).json()["job_id"])
    assert job2["book_id"] == book["id"] and state["epub_hits"] == 2

    # SSE stream ends with the terminal state.
    with c.stream("GET", f"/discover/install/{job_id}/events") as r:
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    assert events[-1]["status"] == "installed"


def test_install_download_error(app_client):
    c, _ = app_client
    body = {**INSTALL, "external_id": "404", "download_url": "https://files.test/missing.epub"}
    job = wait_job(c, c.post("/discover/install", json=body).json()["job_id"])
    assert job["status"] == "error" and "404" in job["error"]
    assert c.get("/books").json() == []


# ---------- import preview / migration ----------


def test_preview_and_confirm(client: TestClient):
    files = {"file": ("w.fb2", samples.make_fb2(), "application/xml")}
    pv = client.post("/books/preview", files=files).json()
    assert pv["title"] == "Война и мир" and pv["language"] == "ru" and pv["format"] == "fb2"
    body = {
        "upload_id": pv["upload_id"],
        "title": "War and Peace",
        "author": "Tolstoy",
        "language": "ru",
        "target_language": "en",
    }
    book = client.post("/books/confirm", json=body).json()
    assert (book["title"], book["target_language"], book["has_cover"]) == (
        "War and Peace",
        "en",
        True,
    )
    assert client.post("/books/confirm", json=body).status_code == 404  # single use
    assert client.get("/books/formats").json()["formats"]


def test_lookup_uses_book_language(client: TestClient):
    files = {"file": ("w.fb2", samples.make_fb2(), "application/xml")}
    book = client.post("/books", files=files).json()
    assert book["language"] == "ru"
    r = client.post(
        "/lookup", json={"text": "абзац", "sentence": "Первый абзац.", "book_id": book["id"]}
    )
    assert r.status_code == 200
    assert client.get("/vocab", params={"lang": "ru"}).json()[0]["lemma"] == "абзац"
    assert client.get("/vocab").json() == []  # global language (en) unaffected


def test_migrates_legacy_database(tmp_path: Path):
    db = tmp_path / "studapl.db"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE books (id INTEGER PRIMARY KEY, title VARCHAR(500) NOT NULL, "
        "author VARCHAR(300) NOT NULL, format VARCHAR(10) NOT NULL, chapters_json TEXT NOT NULL, "
        "chapter_count INTEGER NOT NULL, word_count INTEGER NOT NULL, progress_chapter INTEGER "
        "NOT NULL, progress_fraction FLOAT NOT NULL, created_at DATETIME NOT NULL, "
        "last_opened_at DATETIME)"
    )
    chapters = [{"title": "Old", "paragraphs": ["Legacy text one.", "Two."]}]
    con.execute(
        "INSERT INTO books VALUES (1, 'Legacy', '', 'txt', ?, 1, 4, 0, 0, '2025-01-01', NULL)",
        (json.dumps(chapters),),
    )
    con.commit()
    con.close()

    app = create_app(tmp_path, TOKEN)
    with TestClient(app, headers={"x-app-token": TOKEN}) as c:
        book = c.get("/books/1").json()
        assert book["toc"] == [{"index": 0, "title": "Old"}]
        blocks = c.get("/books/1/chapters/0").json()["blocks"]
        assert blocks == [{"type": "p", "text": "Legacy text one."}, {"type": "p", "text": "Two."}]
        # New uploads work on the migrated schema (legacy NOT NULL column).
        files = {"file": ("n.txt", b"Hello new world.", "text/plain")}
        assert c.post("/books", files=files).status_code == 200
    create_app(tmp_path, TOKEN)  # migration is idempotent


# ---------- additional sources ----------

GOOGLE_JSON = {
    "totalItems": 1,
    "items": [
        {
            "id": "gb1",
            "volumeInfo": {
                "title": "The Odyssey",
                "authors": ["Homer"],
                "language": "en",
                "description": "<p>Epic poem.</p>",
                "imageLinks": {"thumbnail": "http://books.google.com/x?id=gb1&zoom=1&edge=curl"},
            },
            "accessInfo": {"epub": {"downloadLink": "https://books.google.com/dl/gb1.epub"}},
        },
        {"id": "nodl", "volumeInfo": {"title": "No link"}, "accessInfo": {}},
    ],
}
WIKISOURCE_JSON = {
    "continue": {"sroffset": 20},
    "query": {"search": [{"title": "The Odyssey (Butler)", "snippet": "<span>Cântul</span> I"}]},
}
FEEDBOOKS_ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:dcterms="http://purl.org/dc/terms/">
  <entry>
    <id>https://catalog.feedbooks.com/book/1234</id>
    <title>L'Odyssée</title>
    <author><name>Homère</name></author>
    <dcterms:language>fr</dcterms:language>
    <link rel="http://opds-spec.org/image" type="image/jpeg" href="https://fb.test/c.jpg"/>
    <link rel="http://opds-spec.org/image/thumbnail" type="image/jpeg" href="https://fb.test/t.jpg"/>
    <link rel="http://opds-spec.org/acquisition" type="application/epub+zip"
          href="https://fb.test/1234.epub"/>
  </entry>
</feed>"""
ARCHIVE_JSON = {
    "response": {
        "numFound": 1,
        "docs": [
            {
                "identifier": "odysseyhomer00",
                "title": "The Odyssey, illustrated by Flaxman",
                "creator": "Homer",
                "language": ["eng"],
            }
        ],
    }
}


def test_new_source_normalizers():
    from app.discovery.book_discovery_service import (
        normalize_archiveorg,
        normalize_googlebooks,
        normalize_wikisource,
        parse_opds_entries,
    )

    g = normalize_googlebooks(GOOGLE_JSON["items"][0])
    assert g is not None and g.source == "googlebooks" and g.available_formats == ["epub"]
    assert g.cover_url.startswith("https://") and "zoom=2" in g.cover_url
    assert "edge=curl" not in g.cover_url and g.summary == "Epic poem."
    assert normalize_googlebooks(GOOGLE_JSON["items"][1]) is None

    w = normalize_wikisource(WIKISOURCE_JSON["query"]["search"][0], "ro")
    assert w.external_id == "ro:The Odyssey (Butler)" and w.summary == "Cântul I"
    assert w.download_url == (
        "https://ws-export.wmcloud.org/?format=epub&lang=ro&page=The+Odyssey+%28Butler%29"
    )

    (f,) = parse_opds_entries(FEEDBOOKS_ATOM, "feedbooks")
    assert (f.external_id, f.language, f.authors) == ("1234", "fr", ["Homère"])
    assert f.cover_url == "https://fb.test/c.jpg" and f.download_url.endswith("1234.epub")

    a = normalize_archiveorg(ARCHIVE_JSON["response"]["docs"][0])
    assert a is not None and a.language == "en" and a.authors == ["Homer"]
    assert a.cover_url == "https://archive.org/services/img/odysseyhomer00"
    assert a.download_url == "https://archive.org/download/odysseyhomer00/odysseyhomer00.epub"


def new_sources_transport(google_status: int = 200) -> httpx.MockTransport:
    def handler(req: httpx.Request) -> httpx.Response:
        host = req.url.host
        if host == "www.googleapis.com":
            assert req.url.params["filter"] == "free-ebooks" and req.url.params["key"]
            if google_status != 200:
                return httpx.Response(google_status, json={"error": "bad key"})
            return httpx.Response(200, json=GOOGLE_JSON)
        if host.endswith("wikisource.org"):
            assert CONTACT in req.headers["user-agent"]
            return httpx.Response(200, json=WIKISOURCE_JSON)
        if host == "catalog.feedbooks.com":
            return httpx.Response(200, text=FEEDBOOKS_ATOM)
        if host == "archive.org":
            assert "mediatype:texts" in req.url.params["q"]
            assert "NOT access-restricted-item:true" in req.url.params["q"]
            return httpx.Response(200, json=ARCHIVE_JSON)
        return httpx.Response(404)

    return httpx.MockTransport(handler)


NEW4 = ["googlebooks", "wikisource", "feedbooks", "archiveorg"]
CONTACT = "reader@example.org"


def test_new_sources_search():
    async def run():
        async with make_client(new_sources_transport()) as client:
            return await DiscoveryService(client, "key", CONTACT).search("odyssey", "", 1, NEW4)

    page = asyncio.run(run())
    assert {r.source for r in page.results} == set(NEW4)
    assert page.errors == [] and page.warnings == [] and page.has_more


@pytest.mark.parametrize(
    ("key", "status", "warning"), [(None, 200, "no API key"), ("k", 403, "403")]
)
def test_google_key_problems_are_warnings(key, status, warning):
    async def run():
        async with make_client(new_sources_transport(status)) as client:
            return await DiscoveryService(client, key, CONTACT).search("odyssey", "", 1, NEW4)

    page = asyncio.run(run())
    assert len(page.warnings) == 1 and warning in page.warnings[0]
    assert page.errors == []
    assert "googlebooks" not in {r.source for r in page.results}
    assert {"wikisource", "feedbooks", "archiveorg"} <= {r.source for r in page.results}


def test_sources_filter_via_api(tmp_path: Path):
    app = create_app(tmp_path, TOKEN)
    app.state.http = make_client(new_sources_transport())
    app.state.google_books_key = "k"
    app.state.discovery_contact = CONTACT
    with TestClient(app, headers={"x-app-token": TOKEN}) as c:
        page = c.get("/discover/search", params={"q": "odyssey", "sources": "archiveorg"}).json()
    assert [r["source"] for r in page["results"]] == ["archiveorg"]


# ---------- install fallbacks and error messages ----------


def install_app(tmp_path: Path, handler) -> TestClient:
    app = create_app(tmp_path / "data", TOKEN)
    app.state.http = make_client(httpx.MockTransport(handler))
    app.state.install_backoff = 0
    return TestClient(app, headers={"x-app-token": TOKEN})


ODYSSEY = {
    "source": "gutendex",
    "external_id": "1727",
    "title": "The Odyssey",
    "authors": ["Homer"],
    "language": "en",
    "download_url": "https://www.gutenberg.org/ebooks/1727.epub3.images",
}


def test_install_falls_back_to_gutenberg_mirror(tmp_path: Path):
    epub = samples.make_epub(tmp_path, title="The Odyssey", with_cover=False)
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        assert req.headers["user-agent"].startswith("Mozilla/5.0")
        assert "application/epub+zip" in req.headers["accept"]
        if req.url.path == "/ebooks/1727.epub3.images":
            return httpx.Response(403)
        if req.url.path == "/ebooks/1727.epub.noimages":
            return httpx.Response(200, text="<!DOCTYPE html><html>Mirror error</html>")
        if req.url.path == "/ebooks/1727.epub.images":
            return httpx.Response(200, content=epub)
        return httpx.Response(404)

    with install_app(tmp_path, handler) as c:
        job = wait_job(c, c.post("/discover/install", json=ODYSSEY).json()["job_id"])
        assert job["status"] == "installed", job
    assert [u.rsplit("/", 1)[-1] for u in seen] == [
        "1727.epub3.images",
        "1727.epub.noimages",
        "1727.epub.images",
    ]


def test_install_reports_real_errors(tmp_path: Path):
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith(".txt.utf-8"):
            raise httpx.ReadTimeout("", request=req)
        return httpx.Response(404)

    with install_app(tmp_path, handler) as c:
        job = wait_job(c, c.post("/discover/install", json=ODYSSEY).json()["job_id"])
    assert job["status"] == "error"
    assert job["error"].startswith("All 5 download links failed")
    assert "Timed out (www.gutenberg.org)" in job["error"]


def test_install_single_link_error_is_specific(tmp_path: Path):
    body = {**ODYSSEY, "source": "archiveorg", "external_id": "x"}
    body["download_url"] = "https://archive.org/download/x/x.epub"
    with install_app(tmp_path, lambda req: httpx.Response(401)) as c:
        job = wait_job(c, c.post("/discover/install", json=body).json()["job_id"])
    assert job["error"] == "HTTP 401 (archive.org)"


GUTENBERG_OPDS_XML = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry><id>https://www.gutenberg.org/ebooks/subjects/search.opds/?query=odyssey</id>
    <title>Subjects</title></entry>
  <entry><id>https://www.gutenberg.org/ebooks/1727.opds</id>
    <title>The Odyssey</title><content type="text">Homer</content></entry>
  <link rel="next" href="/ebooks/search.opds/?query=odyssey&amp;start_index=26"/>
</feed>"""


def test_gutendex_down_falls_back_to_gutenberg_opds():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "gutendex.com":
            return httpx.Response(503)
        if req.url.host == "www.gutenberg.org":
            assert req.url.params["query"] == "odyssey l.en"
            return httpx.Response(200, text=GUTENBERG_OPDS_XML)
        return httpx.Response(404)

    async def run():
        async with make_client(httpx.MockTransport(handler)) as client:
            return await DiscoveryService(client).search("odyssey", "en", 1, ["gutendex"])

    page = asyncio.run(run())
    assert page.errors == [] and page.has_more
    (r,) = page.results
    assert (r.source, r.external_id, r.authors, r.language) == ("gutendex", "1727", ["Homer"], "en")
    assert r.download_url == "https://www.gutenberg.org/ebooks/1727.epub3.images"


def test_optional_sources_are_quiet_in_all_sources_mode():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "archive.org":
            return httpx.Response(200, json=ARCHIVE_JSON)
        return httpx.Response(403)  # feedbooks / standard ebooks blocked, others too

    async def run(sources):
        async with make_client(httpx.MockTransport(handler)) as client:
            return await DiscoveryService(client, "k").search("odyssey", "", 1, sources)

    all_page = asyncio.run(run(None))
    # quiet: standardebooks, feedbooks, wikisource (no contact); loud: the rest
    assert set(all_page.errors) == {"gutendex", "openlibrary"}
    assert all(not w.startswith("Wikisource") for w in all_page.warnings)
    explicit = asyncio.run(run(["feedbooks", "wikisource"]))
    assert explicit.errors == ["feedbooks"]
    assert explicit.warnings and explicit.warnings[0].startswith("Wikisource")


def test_relevance_ranks_real_book_above_catalog_noise():
    from app.discovery.book_discovery_service import DiscoverResult

    def mk(title: str, authors: list[str], source: str = "archiveorg") -> DiscoverResult:
        return DiscoverResult(
            external_id=title, source=source, title=title, authors=authors, language="en",
            cover_url="", summary="", available_formats=["epub"], download_url="x",
        )  # fmt: skip

    docs = [
        mk("1977 Books and Pamphlets July-Dec/R", []),
        mk("Air Corps News Letter", []),
        mk("The Little Prince: a reader's guide", ["J. Critic"]),
        mk("The Little Prince", ["Antoine de Saint-Exupéry"]),
        mk("Little Witch Academia: Ruins of the Star Prince", ["Mr.Adelie"]),
    ]

    class Fixed(DiscoveryService):
        async def search_archiveorg(self, q, lang, page):
            return docs, False

    async def run():
        async with make_client(httpx.MockTransport(lambda r: httpx.Response(404))) as client:
            return await Fixed(client).search("The Little Prince", "", 1, ["archiveorg"])

    titles = [r.title for r in asyncio.run(run()).results]
    assert titles[0] == "The Little Prince"
    assert titles[1] == "The Little Prince: a reader's guide"
    assert "Air Corps News Letter" not in titles
    assert "1977 Books and Pamphlets July-Dec/R" not in titles


def test_archive_query_matches_title_or_creator():
    seen: dict[str, str] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["q"] = req.url.params["q"]
        return httpx.Response(200, json={"response": {"numFound": 0, "docs": []}})

    async def run():
        async with make_client(httpx.MockTransport(handler)) as client:
            await DiscoveryService(client).search_archiveorg('little "prince" OR', "", 1)

    asyncio.run(run())
    assert seen["q"].startswith("(title:(little prince) OR creator:(little prince))")


def test_install_resolves_real_archive_file_name(tmp_path: Path):
    epub = samples.make_epub(tmp_path, title="Robin Hood", with_cover=False)
    meta = {
        "metadata": {"identifier": "robin"},
        "files": [{"name": "The Merry Adventures of Robin Hood.epub", "format": "EPUB"}],
    }

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/metadata/robin":
            return httpx.Response(200, json=meta)
        if req.url.path == "/download/robin/The Merry Adventures of Robin Hood.epub":
            return httpx.Response(200, content=epub)
        return httpx.Response(404)

    body = {
        "source": "archiveorg",
        "external_id": "robin",
        "title": "Robin Hood",
        "download_url": "https://archive.org/download/robin/robin.epub",
    }
    with install_app(tmp_path, handler) as c:
        job = wait_job(c, c.post("/discover/install", json=body).json()["job_id"])
        assert job["status"] == "installed", job
        book = c.get(f"/books/{job['book_id']}").json()
        assert book["chapter_count"] == 2


def test_install_rejects_lending_library_item(tmp_path: Path):
    meta = {"metadata": {"access-restricted-item": "true"}, "files": []}

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=meta)

    body = {"source": "archiveorg", "external_id": "lent", "download_url": "https://archive.org/x"}
    with install_app(tmp_path, handler) as c:
        job = wait_job(c, c.post("/discover/install", json=body).json()["job_id"])
    assert job["status"] == "error" and "lending-library" in job["error"]


def test_job_status_serializes_while_stream_is_waiting():
    """Regression: asdict() deep-copied the Event's waiters and crashed the SSE/status calls."""
    from app.discovery.installer import new_job

    async def run():
        job = new_job(("gutendex", "1"))
        waiter = asyncio.create_task(job.changed.wait())
        await asyncio.sleep(0)  # the waiter now holds a future inside the Event
        snapshot = job.public()
        job.update(status="downloading", progress=0.5)
        await waiter
        return snapshot, job.public()

    before, after = asyncio.run(run())
    assert before["status"] == "queued" and after["progress"] == 0.5
    assert set(after) == {
        "id",
        "status",
        "progress",
        "bytes",
        "total",
        "book_id",
        "error",
        "version",
    }


def test_gutenberg_audiobooks_are_skipped_and_explained(tmp_path: Path):
    assert normalize_gutendex({**GUTENDEX_JSON["results"][0], "media_type": "Sound"}) is None

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/ebooks/23977.opds":
            return httpx.Response(200, text="<p>Category: Sound</p>")
        return httpx.Response(404)

    body = {
        **ODYSSEY,
        "external_id": "23977",
        "download_url": "https://www.gutenberg.org/ebooks/23977.epub3.images",
    }
    with install_app(tmp_path, handler) as c:
        job = wait_job(c, c.post("/discover/install", json=body).json()["job_id"])
    assert job["status"] == "error" and "audiobook" in job["error"]
