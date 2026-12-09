import httpx

from .base import AIError, ChatProvider, get_ai_client, http_error

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiProvider(ChatProvider):
    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model

    async def _chat(self, prompt: str) -> str:
        if not self.api_key:
            raise AIError("Gemini API key is not set. Add it in Settings.")
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
        }
        try:
            r = await get_ai_client().post(
                URL.format(model=self.model),
                json=body,
                headers={"x-goog-api-key": self.api_key},
                timeout=30,
            )
            r.raise_for_status()
            data = r.json()
        except httpx.HTTPError as e:
            raise http_error("Gemini", e) from e
        try:
            return data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as e:
            raise AIError("Gemini returned an empty response (possibly blocked).") from e
