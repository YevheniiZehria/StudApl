from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.ai import AIError, Explanation, Nuance
from app.main import create_app

TOKEN = "test-token"


class FakeProvider:
    calls = 0
    fail = False

    async def explain(self, text: str, sentence: str, src: str, tgt: str) -> Explanation:
        FakeProvider.calls += 1
        if FakeProvider.fail:
            raise AIError("offline")
        lemma = "run" if text.lower() in ("ran", "running") else text.lower()
        return Explanation(
            lemma=lemma,
            translation=f"tr:{text}",
            explanation=f"ctx:{sentence}",
            pos="verb",
            ipa="x",
        )

    async def nuance(self, text: str, sentence: str, src: str, tgt: str) -> Nuance:
        FakeProvider.calls += 1
        if FakeProvider.fail:
            raise AIError("offline")
        return Nuance(
            lemma=text.lower(),
            pos="verb",
            grammar="past simple",
            synonyms=[{"word": "dash", "register": "casual"}],
            trap="",
        )


@pytest.fixture
def client(tmp_path: Path):
    FakeProvider.calls = 0
    FakeProvider.fail = False
    app = create_app(tmp_path, TOKEN)
    app.state.provider_factory = lambda s, sec: FakeProvider()
    with TestClient(app, headers={"x-app-token": TOKEN}) as c:
        yield c
