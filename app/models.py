from typing import Literal, Optional

from pydantic import BaseModel

JobStatus = Literal["queued", "processing", "succeeded", "failed"]


class EnhanceJob(BaseModel):
    jobId: str
    status: JobStatus
    resultUrl: Optional[str] = None
    error: Optional[str] = None


class UploadResult(BaseModel):
    uploadId: str
    url: str
    bytes: int
    contentType: str
