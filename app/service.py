import base64

import httpx


async def fetch_bytes(client: httpx.AsyncClient, url: str, timeout: float) -> bytes:
    if url.startswith("data:"):
        _, b64 = url.split(",", 1)
        return base64.b64decode(b64)
    r = await client.get(url, timeout=timeout)
    r.raise_for_status()
    return r.content


def _output_url(prediction: dict):
    out = prediction.get("output")
    if isinstance(out, list):
        return out[0] if out else None
    if isinstance(out, str):
        return out
    return None


async def finalize_prediction(state, prediction: dict) -> None:
    """Idempotently applies a Replicate prediction (from webhook or poller) to a job."""
    replicate_id = prediction.get("id")
    if not replicate_id:
        return
    job_id = await state.jobs.job_id_for_replicate(replicate_id)
    if not job_id:
        return

    status_ = prediction.get("status")
    if status_ == "succeeded":
        url = _output_url(prediction)
        if not url:
            await state.jobs.mark_failed(job_id, "No output produced.")
            return
        try:
            data = await fetch_bytes(state.client, url, state.settings.request_timeout_seconds)
        except httpx.HTTPError as exc:
            await state.jobs.mark_failed(job_id, f"Failed to download result: {exc}")
            return
        state.storage.save_bytes(state.storage.result_path(job_id), data)
        await state.jobs.mark_succeeded(job_id)
    elif status_ in ("failed", "canceled"):
        await state.jobs.mark_failed(job_id, prediction.get("error") or f"Prediction {status_}.")
    # else: still processing -> leave as-is


async def reconcile_once(state) -> None:
    """Poller safety net: refresh any non-terminal jobs directly from Replicate."""
    for job in await state.jobs.pending_with_replicate():
        try:
            prediction = await state.replicate.get_prediction(job["replicate_id"])
            await finalize_prediction(state, prediction)
        except Exception:
            continue
