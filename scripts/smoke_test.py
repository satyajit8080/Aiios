import base64
import io
import os

os.environ["REPLICATE_API_TOKEN"] = "dummy"
os.environ["STORAGE_DIR"] = "./storage_test"
os.environ["PUBLIC_BASE_URL"] = ""
os.environ["POLL_INTERVAL_SECONDS"] = "3600"    # disable poller interference
os.environ["CLEANUP_INTERVAL_SECONDS"] = "3600"
os.environ["REQUEST_TIMEOUT_SECONDS"] = "5"

from PIL import Image
from fastapi.testclient import TestClient
from app.main import app

buf = io.BytesIO()
Image.new("RGB", (48, 32), (120, 90, 200)).save(buf, format="PNG")
png = buf.getvalue()
data_uri = "data:image/png;base64," + base64.b64encode(png).decode()

_counter = {"n": 0}

async def fake_create(image_data_uri, scale, face_enhance, webhook=None):
    assert image_data_uri.startswith("data:image/"), "image must be sent as data URI"
    assert scale in (2, 4)
    _counter["n"] += 1
    return {"id": f"pred_{_counter['n']}", "status": "starting"}

async def fake_get(prediction_id):
    return {"id": prediction_id, "status": "succeeded", "output": data_uri}

with TestClient(app) as client:
    app.state.replicate.create_prediction = fake_create
    app.state.replicate.get_prediction = fake_get

    assert client.get("/healthz").json()["status"] == "ok"

    r = client.post("/v1/uploads", files={"file": ("in.png", png, "image/png")})
    assert r.status_code == 200, r.text
    up = r.json()
    assert up["uploadId"] and up["bytes"] == len(png)

    # validation: bad type rejected
    r = client.post("/v1/uploads", files={"file": ("in.txt", b"hello", "text/plain")})
    assert r.status_code == 415, r.text

    # validation: bad scale rejected
    r = client.post("/v1/enhance", files={"file": ("in.png", png, "image/png")},
                    data={"scale": "3", "face_enhance": "false", "mode": "standard"})
    assert r.status_code == 400, r.text

    # happy path via WEBHOOK finalize
    r = client.post("/v1/enhance", files={"file": ("in.png", png, "image/png")},
                    data={"scale": "4", "face_enhance": "true", "mode": "standard"})
    assert r.status_code == 200, r.text
    job = r.json()
    assert job["status"] == "processing", job
    job_id = job["jobId"]
    rid = app.state.jobs._jobs[job_id]["replicate_id"]

    r = client.post("/hooks/replicate",
                    json={"id": rid, "status": "succeeded", "output": data_uri})
    assert r.status_code == 200 and r.json()["ok"] is True, r.text

    r = client.get(f"/v1/enhance/{job_id}")
    job = r.json()
    assert job["status"] == "succeeded", job
    assert job["resultUrl"] and job["resultUrl"].endswith(f"/v1/enhance/{job_id}/image")
    assert job["error"] is None

    r = client.get(f"/v1/enhance/{job_id}/image")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/"), r.text

    # failed prediction path
    r = client.post("/v1/enhance", files={"file": ("in.png", png, "image/png")},
                    data={"scale": "2", "face_enhance": "false", "mode": "standard"})
    jid2 = r.json()["jobId"]
    rid2 = app.state.jobs._jobs[jid2]["replicate_id"]
    r = client.post("/hooks/replicate",
                    json={"id": rid2, "status": "failed", "error": "boom"})
    assert r.status_code == 200
    job2 = client.get(f"/v1/enhance/{jid2}").json()
    assert job2["status"] == "failed" and job2["error"] == "boom", job2

    # unknown job -> 404
    assert client.get("/v1/enhance/does-not-exist").status_code == 404

print("SMOKE OK")
