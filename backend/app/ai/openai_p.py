import httpx

from .base import AIError, Explanation, build_prompt, http_error, parse_explanation

URL = "https://api.openai.com/v1/chat/completions"


class OpenAIProvider:
    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model

    async def explain(self, text: str, sentence: str, src: str, tgt: str) -> Explanation:
        if not self.api_key:
            raise AIError("OpenAI API key is not set. Add it in Settings.")
        body = {
            "model": self.model,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": build_prompt(text, sentence, src, tgt)}],
        }
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                r = await client.post(
                    URL, json=body, headers={"Authorization": f"Bearer {self.api_key}"}
                )
                r.raise_for_status()
                data = r.json()
        except httpx.HTTPError as e:
            raise http_error("OpenAI", e) from e
        try:
            raw = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise AIError("OpenAI returned an empty response.") from e
        return parse_explanation(raw, text)
