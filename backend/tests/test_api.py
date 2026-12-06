import io
import time

from fastapi.testclient import TestClient

from .conftest import FakeProvider


def test_token_required(client: TestClient):
    assert client.get("/health", headers={"x-app-token": ""}).status_code == 200
    assert client.get("/books", headers={"x-app-token": "wrong"}).status_code == 401


def test_lookup_caches_and_records(client: TestClient):
    body = {"text": "Ran", "sentence": "She ran home."}
    r = client.post("/lookup", json=body).json()
    assert r["source"] == "ai" and r["lemma"] == "run" and r["status"] == "learning"
    r2 = client.post("/lookup", json=body).json()
    assert r2["source"] == "cache"
    assert FakeProvider.calls == 1

    t = time.perf_counter()
    c = client.get("/lookup/cached", params=body)
    assert c.status_code == 200 and c.json()["source"] == "cache"
    assert time.perf_counter() - t < 0.2

    # same word, other sentence: generic preview available, full lookup calls AI
    g = client.get("/lookup/cached", params={"text": "ran", "sentence": "He ran."}).json()
    assert g["source"] == "cache-generic"

    statuses = client.get("/vocab/statuses").json()
    assert statuses["ran"] == "learning" and statuses["run"] == "learning"


def test_offline_falls_back_to_generic(client: TestClient):
    client.post("/lookup", json={"text": "dog", "sentence": "A dog."})
    FakeProvider.fail = True
    r = client.post("/lookup", json={"text": "dog", "sentence": "Another dog."})
    assert r.status_code == 200 and r.json()["source"] == "cache-generic"
    r = client.post("/lookup", json={"text": "cat", "sentence": "A cat."})
    assert r.status_code == 502 and "offline" in r.json()["detail"]


def test_contexts_and_status(client: TestClient):
    client.post("/lookup", json={"text": "running", "sentence": "I was running."})
    client.post("/lookup", json={"text": "ran", "sentence": "She ran home."})
    words = client.get("/vocab").json()
    assert len(words) == 1 and len(words[0]["contexts"]) == 2
    wid = words[0]["id"]
    assert client.patch(f"/vocab/{wid}", json={"status": "known"}).json()["status"] == "known"
    assert client.get("/vocab/stats").json() == {"learning": 0, "known": 1}
    assert client.delete(f"/vocab/{wid}").status_code == 204
    assert client.get("/vocab/statuses").json() == {}


def test_review_flow(client: TestClient):
    wid = client.post("/lookup", json={"text": "dog", "sentence": "A dog."}).json()["word_id"]
    due = client.get("/review/due").json()
    assert [w["id"] for w in due] == [wid]
    r = client.post(f"/review/{wid}", json={"grade": "good"}).json()
    assert r["reps"] == 1 and r["status"] == "learning"
    assert client.get("/review/due").json() == []
    assert len(client.get("/review/due", params={"all": True}).json()) == 1
    assert client.post(f"/review/{wid}", json={"grade": "known"}).json()["status"] == "known"


def test_txt_import_and_progress(client: TestClient):
    text = "Chapter 1\n\nIt was a dark night.\n\nThe end.\n\nChapter 2\n\nMorning came.\n\nMore."
    files = {"file": ("story.txt", io.BytesIO(text.encode()), "text/plain")}
    book = client.post("/books", files=files).json()
    assert book["title"] == "story" and book["chapter_count"] == 2
    full = client.get(f"/books/{book['id']}").json()
    assert [t["title"] for t in full["toc"]] == ["Chapter 1", "Chapter 2"]
    ch = client.get(f"/books/{book['id']}/chapters/1").json()
    assert [b["text"] for b in ch["blocks"]] == ["Chapter 2", "Morning came.", "More."]
    assert ch["blocks"][0]["type"] == "h"
    r = client.patch(f"/books/{book['id']}/progress", json={"chapter": 1, "fraction": 0.5})
    assert r.json()["progress_chapter"] == 1
    assert client.delete(f"/books/{book['id']}").status_code == 204
    assert client.get("/books").json() == []


def test_text_book_and_bad_type(client: TestClient):
    body = {"title": "P", "chapters": [{"title": "Page 1", "paragraphs": ["Hello there."]}]}
    assert client.post("/books/text", json=body).json()["format"] == "pdf"
    files = {"file": ("x.doc", io.BytesIO(b"x"), "application/msword")}
    assert client.post("/books", files=files).status_code == 415


def test_epub_import(client: TestClient, tmp_path):
    from ebooklib import epub

    b = epub.EpubBook()
    b.set_identifier("id1")
    b.set_title("My Book")
    b.add_author("Jane Doe")
    ch = epub.EpubHtml(title="One", file_name="c1.xhtml")
    ch.content = "<h1>One</h1><p>First paragraph of the book.</p><p>Second one here.</p>"
    b.add_item(ch)
    b.add_item(epub.EpubNcx())
    b.add_item(epub.EpubNav())
    b.spine = ["nav", ch]
    path = tmp_path / "b.epub"
    epub.write_epub(str(path), b)

    files = {"file": ("b.epub", path.open("rb"), "application/epub+zip")}
    book = client.post("/books", files=files).json()
    assert book["title"] == "My Book" and book["author"] == "Jane Doe"
    full = client.get(f"/books/{book['id']}").json()
    idx = next(t["index"] for t in full["toc"] if t["title"] == "One")
    ch1 = client.get(f"/books/{book['id']}/chapters/{idx}").json()
    assert "First paragraph of the book." in [b["text"] for b in ch1["blocks"]]


def test_settings(client: TestClient):
    s = client.get("/settings").json()
    assert s["provider"] == "gemini" and s["tgt_lang"] == "ro" and s["has_gemini_key"] is False
    client.post("/settings/secrets", json={"gemini_api_key": "k"})
    s = client.put("/settings", json={"font_size": 22, "bogus": "x"}).json()
    assert s["font_size"] == "22" and "bogus" not in s and s["has_gemini_key"] is True
