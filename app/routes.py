import io
import json
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from PIL import Image

from .models import EnhanceJob, UploadResult
from .replicate_client import ReplicateError, to_data_uri
from .service import finalize_prediction
from .webhooks import verify_signature

router = APIRouter()

_EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


async def enforce_rate_limit(request: Request) -> None:
    await request.app.state.rate_limiter(request)


def _validate_image(data: bytes, content_type: str, settings) -> str:
    if content_type not in settings.allowed_types:
        raise HTTPException(415, f"Unsupported content type: {content_type or 'unknown'}")
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"Image exceeds {settings.max_upload_mb} MB limit.")
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            w, h = img.size
    except Exception:
        raise HTTPException(400, "File is not a valid image.")
    if max(w, h) > settings.max_image_dimension:
        raise HTTPException(413, f"Image dimension exceeds {settings.max_image_dimension}px.")
    return _EXT.get(content_type, "img")


def _abs_url(request: Request, path: str) -> str:
    return f"{str(request.base_url).rstrip('/')}{path}"


def _job_response(request: Request, job: dict) -> EnhanceJob:
    result_url = None
    if job["status"] == "succeeded" and job.get("has_result"):
        result_url = _abs_url(request, f"/v1/enhance/{job['job_id']}/image")
    return EnhanceJob(
        jobId=job["job_id"],
        status=job["status"],
        resultUrl=result_url,
        error=job.get("error"),
    )


@router.get("/healthz")
async def healthz():
    return {"status": "ok"}


@router.post("/v1/uploads", response_model=UploadResult, dependencies=[Depends(enforce_rate_limit)])
async def upload(request: Request, file: UploadFile = File(...)):
    state = request.app.state
    data = await file.read()
    ext = _validate_image(data, file.content_type or "", state.settings)
    upload_id = uuid.uuid4().hex
    path = state.storage.upload_path(upload_id, ext)
    state.storage.save_bytes(path, data)
    return UploadResult(
        uploadId=upload_id,
        url=_abs_url(request, f"/files/uploads/{upload_id}.{ext}"),
        bytes=len(data),
        contentType=file.content_type or "",
    )


@router.get("/files/uploads/{name}")
async def get_upload(request: Request, name: str):
    path = request.app.state.storage.uploads / name
    if not path.is_file():
        raise HTTPException(404, "Not found.")
    return FileResponse(path)


@router.post("/v1/enhance", response_model=EnhanceJob, dependencies=[Depends(enforce_rate_limit)])
async def enhance(
    request: Request,
    file: UploadFile = File(...),
    scale: int = Form(4),
    face_enhance: bool = Form(False),
    mode: str = Form("standard"),
):
    state = request.app.state
    if mode != "standard":
        raise HTTPException(400, "Unsupported mode. Only 'standard' is available.")
    if scale not in (2, 4):
        raise HTTPException(400, "scale must be 2 or 4.")

    data = await file.read()
    _validate_image(data, file.content_type or "", state.settings)

    job = await state.jobs.create(scale=scale, face_enhance=face_enhance)
    job_id = job["job_id"]

    data_uri = to_data_uri(data, file.content_type or "image/jpeg")
    base = state.settings.public_base_url.rstrip("/")
    webhook = f"{base}/hooks/replicate" if base else None

    try:
        prediction = await state.replicate.create_prediction(data_uri, scale, face_enhance, webhook)
    except ReplicateError as exc:
        await state.jobs.mark_failed(job_id, str(exc))
        return _job_response(request, await state.jobs.get(job_id))

    await state.jobs.attach_replicate(job_id, prediction["id"])
    return _job_response(request, await state.jobs.get(job_id))


@router.get("/v1/enhance/{job_id}", response_model=EnhanceJob)
async def get_job(request: Request, job_id: str):
    job = await request.app.state.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found.")
    return _job_response(request, job)


@router.get("/v1/enhance/{job_id}/image")
async def get_job_image(request: Request, job_id: str):
    state = request.app.state
    job = await state.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found.")
    path = state.storage.result_path(job_id)
    if not job.get("has_result") or not path.is_file():
        raise HTTPException(404, "Result not available.")
    return FileResponse(path, media_type="image/png")


@router.post("/hooks/replicate")
async def replicate_hook(request: Request):
    state = request.app.state
    body = await request.body()
    if not verify_signature(
        state.webhook_secret, request.headers, body, state.settings.webhook_tolerance_seconds
    ):
        raise HTTPException(401, "Invalid webhook signature.")
    try:
        prediction = json.loads(body)
    except json.JSONDecodeError:
        raise HTTPException(400, "Invalid JSON body.")
    await finalize_prediction(state, prediction)
    return {"ok": True}
