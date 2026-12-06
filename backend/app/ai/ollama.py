import httpx

from .base import AIError, Explanation, build_prompt, http_error, parse_explanation


class OllamaProvider:
    def __init__(self, base_url: str, model: str):
        self.base_url = base_url.rstrip("/")
        self.model = model

    async def explain(self, text: str, sentence: str, src: str, tgt: str) -> Explanation:
        body = {
            "model": self.model,
            "format": "json",
            "stream": False,
            "options": {"temperature": 0.2},
            "messages": [{"role": "user", "content": build_prompt(text, sentence, src, tgt)}],
        }
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                r = await client.post(f"{self.base_url}/api/chat", json=body)
                r.raise_for_status()
                data = r.json()
        except httpx.HTTPError as e:
            raise http_error("Ollama", e) from e
        try:
            raw = data["message"]["content"]
        except (KeyError, TypeError) as e:
            raise AIError("Ollama returned an empty response.") from e
        return parse_explanation(raw, text)
