from .base import AIError, Explanation, Nuance, Provider, close_ai_client
from .gemini import GeminiProvider
from .ollama import OllamaProvider
from .openai_p import OpenAIProvider

__all__ = [
    "AIError",
    "Explanation",
    "Nuance",
    "OllamaProvider",
    "Provider",
    "close_ai_client",
    "make_provider",
]


def make_provider(settings: dict[str, str], secrets: dict[str, str]) -> Provider:
    name = settings.get("provider", "gemini")
    if name == "openai":
        return OpenAIProvider(secrets.get("openai_api_key", ""), settings["openai_model"])
    if name == "ollama":
        return OllamaProvider(settings["ollama_url"], settings["ollama_model"])
    return GeminiProvider(secrets.get("gemini_api_key", ""), settings["gemini_model"])
