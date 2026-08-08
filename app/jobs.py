import asyncio
import json
import time
import uuid
from pathlib import Path
from typing import Optional

TERMINAL = {"succeeded", "failed"}


class JobStore:
    """In-memory job store with lightweight JSON persistence (Phase 1, single worker).
    Phase 2 replaces this with Redis/Postgres."""

    def __init__(self, persist_path: Optional[Path] = None):
        self._jobs: dict[str, dict] = {}
        self._by_replicate: dict[str, str] = {}
        self._lock = asyncio.Lock()
        self._persist_path = persist_path

    def load(self) -> None:
        if self._persist_path and self._persist_path.exists():
            try:
                data = json.loads(self._persist_path.read_text())
                self._jobs = data.get("jobs", {})
                self._by_replicate = {
                    j["replicate_id"]: jid
                    for jid, j in self._jobs.items()
                    if j.get("replicate_id")
                }
            except (json.JSONDecodeError, OSError):
                self._jobs, self._by_replicate = {}, {}

    def _save(self) -> None:
        if not self._persist_path:
            return
        try:
            self._persist_path.write_text(json.dumps({"jobs": self._jobs}))
        except OSError:
            pass

    async def create(self, scale: int, face_enhance: bool) -> dict:
        async with self._lock:
            job_id = uuid.uuid4().hex
            now = time.time()
            job = {
                "job_id": job_id,
                "status": "queued",
                "replicate_id": None,
                "error": None,
                "has_result": False,
                "scale": scale,
                "face_enhance": face_enhance,
                "created_at": now,
                "updated_at": now,
            }
            self._jobs[job_id] = job
            self._save()
            return dict(job)

    async def get(self, job_id: str) -> Optional[dict]:
        async with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    async def attach_replicate(self, job_id: str, replicate_id: str) -> None:
        async with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job["replicate_id"] = replicate_id
            job["status"] = "processing"
            job["updated_at"] = time.time()
            self._by_replicate[replicate_id] = job_id
            self._save()

    async def mark_succeeded(self, job_id: str) -> None:
        async with self._lock:
            job = self._jobs.get(job_id)
            if not job or job["status"] in TERMINAL:
                return
            job["status"] = "succeeded"
            job["has_result"] = True
            job["error"] = None
            job["updated_at"] = time.time()
            self._save()

    async def mark_failed(self, job_id: str, error: str) -> None:
        async with self._lock:
            job = self._jobs.get(job_id)
            if not job or job["status"] in TERMINAL:
                return
            job["status"] = "failed"
            job["error"] = error
            job["updated_at"] = time.time()
            self._save()

    async def job_id_for_replicate(self, replicate_id: str) -> Optional[str]:
        async with self._lock:
            return self._by_replicate.get(replicate_id)

    async def pending_with_replicate(self) -> list[dict]:
        async with self._lock:
            return [
                dict(j)
                for j in self._jobs.values()
                if j["status"] not in TERMINAL and j.get("replicate_id")
            ]

    async def prune(self, ttl_seconds: int) -> int:
        async with self._lock:
            cutoff = time.time() - ttl_seconds
            drop = [jid for jid, j in self._jobs.items() if j["updated_at"] < cutoff]
            for jid in drop:
                j = self._jobs.pop(jid, None)
                if j and j.get("replicate_id"):
                    self._by_replicate.pop(j["replicate_id"], None)
            if drop:
                self._save()
            return len(drop)
