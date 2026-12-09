import asyncio
import json

import httpx
from fastapi.testclient import TestClient

from app.ai import OllamaProvider
from app.ai.base import parse_nuance

from .conftest import FakeProvider


def test_cached_falls_back_to_vocab(client: TestClient):
    client.post("/lookup", json={"text": "dog", "sentence": "A dog."})
    # Changing languages makes the cache keys miss, but the saved word is still instant.
    client.put("/settings", json={"tgt_lang": "de"})
    r = client.get("/lookup/cached", params={"text": "dog", "sentence": "x"})
    assert r.status_code == 200 and r.json()["source"] == "vocab"
    assert client.get("/lookup/cached", params={"text": "cat"}).status_code == 404


def test_prefetch_warms_cache_without_saving(client: TestClient):
    body = {"text": "Wanderer", "sentence": "The wanderer rested."}
    assert client.post("/lookup/prefetch", json=body).status_code == 204
    assert client.post("/lookup/prefetch", json=body).status_code == 204
    assert FakeProvider.calls == 1
    assert client.get("/vocab").json() == []
    assert client.get("/lookup/cached", params=body).json()["source"] == "cache"
    assert client.post("/lookup", json=body).json()["source"] == "cache"
    assert FakeProvider.calls == 1


def test_nuance_parses_and_caches(client: TestClient):
    body = {"text": "ran", "sentence": "She ran home."}
    r = client.post("/lookup/nuance", json=body).json()
    assert r["grammar"] == "past simple"
    assert r["synonyms"] == [{"word": "dash", "register": "casual"}]
    client.post("/lookup/nuance", json=body)
    assert FakeProvider.calls == 1
    FakeProvider.fail = True
    assert client.post("/lookup/nuance", json={"text": "x"}).status_code == 502


def test_parse_nuance_filters_registers():
    raw = json.dumps(
        {"grammar": "g", "synonyms": [{"word": "a", "register": "Formal"}, {"word": "b"}, 3]}
    )
    nu = parse_nuance(raw, "w")
    assert nu.lemma == "w"
    assert nu.synonyms == [{"word": "a", "register": "formal"}, {"word": "b", "register": ""}]


def test_warmup_noop_for_cloud(client: TestClient):
    assert client.post("/ai/warmup").json() == {"started": False}


def test_ollama_payload_keeps_model_warm():
    seen: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(json.loads(req.content))
        content = json.dumps({"lemma": "run", "translation": "tr", "explanation": "e"})
        return httpx.Response(200, json={"message": {"content": content}})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            p = OllamaProvider("http://ollama/", "qwen2.5:7b", client=c)
            await p.warmup()
            return await p.explain("ran", "She ran.", "en", "uk")

    exp = asyncio.run(go())
    assert exp.lemma == "run"
    warm, chat = seen
    assert warm["keep_alive"] == "45m" and warm["options"] == {"num_predict": 1}
    assert chat["keep_alive"] == "45m" and chat["format"] == "json"
    assert chat["options"] == {"temperature": 0.2, "num_predict": 320}


def test_detailed_statuses_and_coverage(client: TestClient):
    body = {"title": "B", "chapters": [{"title": "1", "paragraphs": ["The dog saw the dog."]}]}
    book = client.post("/books/text", json=body).json()
    wid = client.post(
        "/lookup", json={"text": "dog", "sentence": "The dog saw.", "book_id": book["id"]}
    ).json()["word_id"]
    assert client.get("/vocab/statuses", params={"detail": True}).json()["dog"] == "new"
    assert client.get("/vocab/statuses").json()["dog"] == "learning"
    cov = client.get("/books/coverage").json()[str(book["id"])]
    assert cov["saved"] == 1 and cov["coverage"] < 100
    client.patch(f"/vocab/{wid}", json={"status": "known"})
    assert client.get("/books/coverage").json()[str(book["id"])]["coverage"] == 100
