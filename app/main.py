import asyncio
import contextlib
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .jobs import JobStore
from .rate_limit import RateLimiter
from .replicate_client import ReplicateClient
from .routes import router
from .service import reconcile_once
from .storage import Storage


async def _cleanup_loop(app: FastAPI) -> None:
    s = app.state.settings
    while True:
        await asyncio.sleep(s.cleanup_interval_seconds)
        with contextlib.suppress(Exception):
            app.state.storage.cleanup(s.file_ttl_minutes * 60)
            await app.state.jobs.prune(s.file_ttl_minutes * 60)


async def _poll_loop(app: FastAPI) -> None:
    s = app.state.settings
    while True:
        await asyncio.sleep(s.poll_interval_seconds)
        with contextlib.suppress(Exception):
            await reconcile_once(app.state)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    storage = Storage(settings.storage_dir)
    storage.ensure()
    client = httpx.AsyncClient(timeout=settings.request_timeout_seconds)
    replicate = ReplicateClient(
        token=settings.replicate_api_token,
        model=settings.replicate_model,
        version=settings.replicate_model_version,
        client=client,
    )
    jobs = JobStore(persist_path=Path(settings.storage_dir) / "jobs.json")
    jobs.load()

    app.state.settings = settings
    app.state.storage = storage
    app.state.client = client
    app.state.replicate = replicate
    app.state.jobs = jobs
    app.state.rate_limiter = RateLimiter(settings.rate_limit_per_minute, 60)
    app.state.webhook_secret = ""

    # Best-effort: app still boots if Replicate is unreachable.
    await replicate.resolve_version()
    app.state.webhook_secret = await replicate.webhook_secret()

    tasks = [asyncio.create_task(_cleanup_loop(app)), asyncio.create_task(_poll_loop(app))]
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await t
        await client.aclose()


app = FastAPI(title="AI Enhance Backend", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
