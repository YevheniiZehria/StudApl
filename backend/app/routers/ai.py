import asyncio
import contextlib

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..ai import AIError, OllamaProvider
from ..db import get_db
from ..settings_store import get_settings

router = APIRouter(prefix="/ai", tags=["ai"])


@router.post("/warmup")
async def warmup(request: Request, db: Session = Depends(get_db)) -> dict[str, bool]:
    """Preload a local Ollama model into VRAM in the background; no-op for cloud providers."""
    s = get_settings(db)
    provider = request.app.state.provider_factory(s, request.app.state.secrets)
    if not isinstance(provider, OllamaProvider):
        return {"started": False}

    async def run() -> None:
        with contextlib.suppress(AIError):
            await provider.warmup()

    task = asyncio.create_task(run())
    tasks: set = request.app.state.bg_tasks
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return {"started": True}
