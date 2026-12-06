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


class Provider(Protocol):
    async def explain(self, text: str, sentence: str, src: str, tgt: str) -> Explanation: ...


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


def parse_explanation(raw: str, text: str) -> Explanation:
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
