import httpx

from .base import AIError, ChatProvider, get_ai_client, http_error

URL = "https://api.openai.com/v1/chat/completions"


class OpenAIProvider(ChatProvider):
    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model

    async def _chat(self, prompt: str) -> str:
        if not self.api_key:
            raise AIError("OpenAI API key is not set. Add it in Settings.")
        body = {
            "model": self.model,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        }
        try:
            r = await get_ai_client().post(
                URL, json=body, headers={"Authorization": f"Bearer {self.api_key}"}, timeout=30
            )
            r.raise_for_status()
            data = r.json()
        except httpx.HTTPError as e:
            raise http_error("OpenAI", e) from e
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise AIError("OpenAI returned an empty response.") from e
