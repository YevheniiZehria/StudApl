import json
import re
from dataclasses import dataclass
from typing import Protocol

import httpx

LANG_NAMES = {
    "en": "English",
    "ro": "Romanian",
    "ru": "Russian",
    "uk": "Ukrainian",
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "it": "Italian",
    "pt": "Portuguese",
    "pl": "Polish",
    "tr": "Turkish",
    "zh": "Chinese",
    "ja": "Japanese",
}

FIELDS = ("lemma", "translation", "explanation", "pos", "ipa")


class AIError(Exception):
    """Provider failed (network, auth, bad output). Message is user-facing."""


@dataclass
class Explanation:
    lemma: str
    translation: str
    explanation: str
    pos: str
    ipa: str


@dataclass
class Nuance:
    lemma: str
    pos: str
    grammar: str
    synonyms: list[dict[str, str]]
    trap: str


class Provider(Protocol):
    async def explain(self, text: str, sentence: str, src: str, tgt: str) -> Explanation: ...

    async def nuance(self, text: str, sentence: str, src: str, tgt: str) -> Nuance: ...


_client: httpx.AsyncClient | None = None


def get_ai_client() -> httpx.AsyncClient:
    """Shared pooled client: keeps connections (esp. to local Ollama) alive between lookups."""
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(120, connect=10),
            limits=httpx.Limits(max_connections=8, max_keepalive_connections=4),
        )
    return _client


async def close_ai_client() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


class ChatProvider:
    """Providers implement `_chat` (prompt -> raw JSON text); prompts live here."""

    async def _chat(self, prompt: str) -> str:
        raise NotImplementedError

    async def explain(self, text: str, sentence: str, src: str, tgt: str) -> Explanation:
        return parse_explanation(await self._chat(build_prompt(text, sentence, src, tgt)), text)

    async def nuance(self, text: str, sentence: str, src: str, tgt: str) -> Nuance:
        raw = await self._chat(build_nuance_prompt(text, sentence, src, tgt))
        return parse_nuance(raw, text)


def lang_name(code: str) -> str:
    return LANG_NAMES.get(code, code)


def build_prompt(text: str, sentence: str, src: str, tgt: str) -> str:
    kind = "phrase" if " " in text.strip() else "word"
    s, t = lang_name(src), lang_name(tgt)
    ctx = f'Sentence it appears in: "{sentence}"\n' if sentence else ""
    return (
        f"You are a language tutor helping a {t}-speaking learner read a book in {s}.\n"
        f'Target {kind}: "{text}"\n'
        f"{ctx}"
        "Respond with ONLY a JSON object with exactly these keys:\n"
        f'- "lemma": the dictionary form in {s} (for a phrase: its canonical form, '
        'e.g. "give up", "break the ice")\n'
        f'- "translation": a concise {t} translation of the target as used in this sentence\n'
        f'- "explanation": 1-3 sentences in {t} explaining what the target means in this '
        "exact context; point out idioms, phrasal verbs, slang or nuance if relevant\n"
        '- "pos": part of speech in English (noun, verb, adjective, phrasal verb, idiom, ...)\n'
        '- "ipa": IPA transcription of the target as written, without slashes\n'
    )


def build_nuance_prompt(text: str, sentence: str, src: str, tgt: str) -> str:
    s, t = lang_name(src), lang_name(tgt)
    ctx = f'Sentence: "{sentence}"\n' if sentence else ""
    return (
        f"You are a {s} grammar tutor for a {t}-speaking learner.\n"
        f'Target: "{text}"\n'
        f"{ctx}"
        "Respond with ONLY a JSON object with exactly these keys:\n"
        f'- "lemma": the dictionary form in {s}\n'
        '- "pos": part of speech in English\n'
        f'- "grammar": one short sentence in {t} breaking down the form used in this exact '
        "sentence (tense, person, number, case, mood, ... as applicable)\n"
        f'- "synonyms": a list of 2 objects {{"word": a natural {s} synonym fitting this '
        'context, "register": one of "formal", "neutral", "casual", "slang"}\n'
        f'- "trap": one sentence in {t} about a common false friend or learner mistake '
        'with this word, or "" if there is none\n'
    )


REGISTERS = {"formal", "neutral", "casual", "slang"}


def _load_json(raw: str) -> dict:
    raw = raw.strip()
    fence = re.search(r"\{.*\}", raw, re.DOTALL)
    if fence:
        raw = fence.group(0)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise AIError("The AI returned an invalid response. Try again.") from e
    if not isinstance(data, dict):
        raise AIError("The AI returned an invalid response. Try again.")
    return data


def parse_nuance(raw: str, text: str) -> Nuance:
    data = _load_json(raw)
    syns: list[dict[str, str]] = []
    for item in data.get("synonyms") or []:
        if isinstance(item, dict) and str(item.get("word") or "").strip():
            reg = str(item.get("register") or "").strip().lower()
            syns.append(
                {"word": str(item["word"]).strip(), "register": reg if reg in REGISTERS else ""}
            )
    nu = Nuance(
        lemma=str(data.get("lemma") or "").strip() or text,
        pos=str(data.get("pos") or "").strip(),
        grammar=str(data.get("grammar") or "").strip(),
        synonyms=syns[:3],
        trap=str(data.get("trap") or "").strip(),
    )
    if not nu.grammar and not nu.synonyms:
        raise AIError("The AI returned an empty analysis. Try again.")
    return nu


def parse_explanation(raw: str, text: str) -> Explanation:
    data = _load_json(raw)
    vals = {k: str(data.get(k) or "").strip() for k in FIELDS}
    vals["ipa"] = vals["ipa"].strip("/[] ")
    if not vals["translation"]:
        raise AIError("The AI returned no translation. Try again.")
    vals["lemma"] = vals["lemma"] or text
    return Explanation(**vals)


def http_error(provider: str, e: Exception) -> AIError:
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        if code in (401, 403):
            return AIError(f"{provider}: invalid or missing API key.")
        if code == 429:
            return AIError(f"{provider}: rate limit or quota exceeded.")
        if code == 404:
            return AIError(f"{provider}: model not found. Check the model name in Settings.")
        return AIError(f"{provider}: request failed (HTTP {code}).")
    if isinstance(e, httpx.TimeoutException):
        return AIError(f"{provider}: request timed out.")
    return AIError(f"{provider}: cannot connect ({type(e).__name__}). Are you offline?")
