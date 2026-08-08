import time
from pathlib import Path


class Storage:
    def __init__(self, base_dir: str):
        self.base = Path(base_dir)
        self.uploads = self.base / "uploads"
        self.results = self.base / "results"

    def ensure(self) -> None:
        self.uploads.mkdir(parents=True, exist_ok=True)
        self.results.mkdir(parents=True, exist_ok=True)

    def upload_path(self, upload_id: str, ext: str) -> Path:
        return self.uploads / f"{upload_id}.{ext}"

    def result_path(self, job_id: str) -> Path:
        return self.results / f"{job_id}.png"

    @staticmethod
    def save_bytes(path: Path, data: bytes) -> None:
        path.write_bytes(data)

    def cleanup(self, ttl_seconds: int) -> int:
        removed = 0
        cutoff = time.time() - ttl_seconds
        for folder in (self.uploads, self.results):
            if not folder.exists():
                continue
            for f in folder.iterdir():
                try:
                    if f.is_file() and f.stat().st_mtime < cutoff:
                        f.unlink()
                        removed += 1
                except FileNotFoundError:
                    pass
        return removed
