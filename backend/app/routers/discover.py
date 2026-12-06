import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..discovery.book_discovery_service import DiscoveryService, SearchPage
from ..discovery.installer import TERMINAL, InstallIn, Job, new_job, run_install
from ..models import Book

router = APIRouter(prefix="/discover", tags=["discover"])
MAX_JOBS = 100


def _service(request: Request) -> DiscoveryService:
    state = request.app.state
    if state.discovery is None:
        state.discovery = DiscoveryService(
            state.get_http(), state.google_books_key, state.discovery_contact
        )
    return state.discovery


def _job(request: Request, job_id: str) -> Job:
    job = request.app.state.install_jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "Unknown install job")
    return job


@router.get("/search", response_model=SearchPage)
async def search(
    request: Request,
    q: str = Query(default="", max_length=200),
    lang: str = Query(default="", max_length=10),
    page: int = Query(default=1, ge=1, le=500),
    sources: str = Query(default="", max_length=200),
):
    wanted = [x.strip() for x in sources.split(",") if x.strip()] or None
    return await _service(request).search(q, lang, page, wanted)


@router.get("/installed")
def installed(ids: str = "", db: Session = Depends(get_db)) -> dict[str, int]:
    """Map 'source:external_id' → local book id for results already in the library."""
    wanted = {i for i in ids.split(",") if ":" in i}
    if not wanted:
        return {}
    rows = db.execute(select(Book.id, Book.source, Book.external_id).where(Book.external_id != ""))
    return {f"{s}:{e}": bid for bid, s, e in rows if f"{s}:{e}" in wanted}


@router.post("/install")
async def install(body: InstallIn, request: Request) -> dict[str, str]:
    state = request.app.state
    jobs: dict[str, Job] = state.install_jobs
    # Reuse a running job for the same book (double clicks).
    for job in jobs.values():
        if job.status not in TERMINAL and job.key == (body.source, body.external_id):
            return {"job_id": job.id}
    if len(jobs) >= MAX_JOBS:
        for k in [k for k, j in jobs.items() if j.status in TERMINAL][: len(jobs) // 2]:
            jobs.pop(k, None)
    job = new_job((body.source, body.external_id))
    jobs[job.id] = job
    task = asyncio.create_task(
        run_install(
            body,
            job,
            client=state.get_http(),
            session_factory=state.SessionLocal,
            books_dir=state.books_dir,
            covers_dir=state.covers_dir,
            backoff=state.install_backoff,
        )
    )
    state.install_tasks.add(task)
    task.add_done_callback(state.install_tasks.discard)
    return {"job_id": job.id}


@router.get("/install/{job_id}")
def install_status(job_id: str, request: Request) -> dict:
    return _job(request, job_id).public()


@router.get("/install/{job_id}/events")
async def install_events(job_id: str, request: Request):
    job = _job(request, job_id)

    async def stream():
        seen = -1
        while True:
            job.changed.clear()  # before reading version, so no update is missed
            if job.version != seen:
                seen = job.version
                yield f"data: {json.dumps(job.public())}\n\n"
                if job.status in TERMINAL:
                    return
            try:
                await asyncio.wait_for(job.changed.wait(), timeout=5)
            except TimeoutError:
                yield ": keep-alive\n\n"

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )
