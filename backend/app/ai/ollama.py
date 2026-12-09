import httpx

from .base import AIError, ChatProvider, get_ai_client, http_error

KEEP_ALIVE = "45m"  # keep the model resident in VRAM for a whole reading session


class OllamaProvider(ChatProvider):
    def __init__(self, base_url: str, model: str, client: httpx.AsyncClient | None = None):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.client = client

    async def _post(self, body: dict) -> dict:
        client = self.client or get_ai_client()
        try:
            r = await client.post(f"{self.base_url}/api/chat", json=body)
            r.raise_for_status()
            return r.json()
        except httpx.HTTPError as e:
            raise http_error("Ollama", e) from e

    async def _chat(self, prompt: str) -> str:
        data = await self._post(
            {
                "model": self.model,
                "format": "json",
                "stream": False,
                "keep_alive": KEEP_ALIVE,
                "options": {"temperature": 0.2, "num_predict": 320},
                "messages": [{"role": "user", "content": prompt}],
            }
        )
        try:
            return data["message"]["content"]
        except (KeyError, TypeError) as e:
            raise AIError("Ollama returned an empty response.") from e

    async def warmup(self) -> None:
        """Load the model into VRAM with a 1-token request so the first lookup is fast."""
        await self._post(
            {
                "model": self.model,
                "stream": False,
                "keep_alive": KEEP_ALIVE,
                "options": {"num_predict": 1},
                "messages": [{"role": "user", "content": "hi"}],
            }
        )
