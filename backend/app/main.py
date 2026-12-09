import os
import secrets as pysecrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .ai import close_ai_client, make_provider
from .db import make_engine, make_sessionmaker
from .discovery.book_discovery_service import make_client
from .routers import ai, books, discover, lookup, review, settings, vocab

OPEN_PATHS = {"/health"}
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"  # backend/.env (dev)


def create_app(data_dir: Path, token: str | None = None) -> FastAPI:
    data_dir.mkdir(parents=True, exist_ok=True)
    load_dotenv(ENV_FILE, override=False)  # real environment variables win

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        for t in [*app.state.install_tasks, *app.state.bg_tasks]:
            t.cancel()
        if app.state.http is not None:
            await app.state.http.aclose()
        await close_ai_client()

    app = FastAPI(title="StudApl Reader backend", docs_url=None, redoc_url=None, lifespan=lifespan)
    engine = make_engine(data_dir / "studapl.db")
    app.state.engine = engine
    app.state.SessionLocal = make_sessionmaker(engine)
    app.state.secrets = {}
    app.state.provider_factory = make_provider
    app.state.server = None  # set by run.py, used by /shutdown
    storage = data_dir / "storage"
    app.state.books_dir = storage / "books"
    app.state.covers_dir = storage / "covers"
    for d in (app.state.books_dir, app.state.covers_dir):
        d.mkdir(parents=True, exist_ok=True)
    # Online discovery: shared HTTP client (tests may preset app.state.http), jobs, cache.
    app.state.http = None
    app.state.discovery = None
    app.state.install_jobs = {}
    app.state.install_tasks = set()
    app.state.bg_tasks = set()
    app.state.install_backoff = 0.5
    app.state.google_books_key = os.environ.get("GOOGLE_BOOKS_API_KEY", "").strip() or None
    app.state.discovery_contact = os.environ.get("DISCOVERY_CONTACT", "").strip() or None

    def get_http() -> httpx.AsyncClient:
        if app.state.http is None:
            app.state.http = make_client()
        return app.state.http

    app.state.get_http = get_http

    @app.middleware("http")
    async def require_token(request: Request, call_next):
        if (
            token
            and request.method != "OPTIONS"
            and request.url.path not in OPEN_PATHS
            and not pysecrets.compare_digest(request.headers.get("x-app-token", ""), token)
        ):
            return JSONResponse({"detail": "Unauthorized"}, status_code=401)
        return await call_next(request)

    # Added last so it is the outermost middleware and answers CORS preflights.
    # Safe to allow any origin: the server binds to 127.0.0.1 and requires the token.
    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
    )

    for r in (
        ai.router,
        books.router,
        lookup.router,
        vocab.router,
        review.router,
        settings.router,
        discover.router,
    ):
        app.include_router(r)

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/shutdown", status_code=204)
    def shutdown():
        if app.state.server is not None:
            app.state.server.should_exit = True

    return app
