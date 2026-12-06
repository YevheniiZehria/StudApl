import httpx

from .base import AIError, Explanation, build_prompt, http_error, parse_explanation

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiProvider:
    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model

    async def explain(self, text: str, sentence: str, src: str, tgt: str) -> Explanation:
        if not self.api_key:
            raise AIError("Gemini API key is not set. Add it in Settings.")
        body = {
            "contents": [{"parts": [{"text": build_prompt(text, sentence, src, tgt)}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
        }
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                r = await client.post(
                    URL.format(model=self.model),
                    json=body,
                    headers={"x-goog-api-key": self.api_key},
                )
                r.raise_for_status()
                data = r.json()
        except httpx.HTTPError as e:
            raise http_error("Gemini", e) from e
        try:
            raw = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as e:
            raise AIError("Gemini returned an empty response (possibly blocked).") from e
        return parse_explanation(raw, text)
