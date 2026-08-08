import base64
from typing import Optional

import httpx

API = "https://api.replicate.com/v1"
# Known-good version if latest-version resolution fails (verified 2025-10).
FALLBACK_VERSION = "b3ef194191d13140337468c916c2c5b96dd0cb06dffc032a022a31807f6a5ea8"


class ReplicateError(Exception):
    pass


class ReplicateClient:
    def __init__(self, token: str, model: str, version: str, client: httpx.AsyncClient):
        self.token = token
        self.model = model
        self._version = version
        self.client = client

    @property
    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}

    async def resolve_version(self) -> str:
        if self._version:
            return self._version
        try:
            r = await self.client.get(f"{API}/models/{self.model}", headers=self.headers)
            r.raise_for_status()
            self._version = r.json()["latest_version"]["id"]
        except (httpx.HTTPError, KeyError, ValueError):
            self._version = FALLBACK_VERSION
        return self._version

    async def webhook_secret(self) -> str:
        try:
            r = await self.client.get(f"{API}/webhooks/default/secret", headers=self.headers)
            r.raise_for_status()
            return r.json().get("key", "")
        except (httpx.HTTPError, ValueError):
            return ""

    async def create_prediction(
        self,
        image_data_uri: str,
        scale: int,
        face_enhance: bool,
        webhook: Optional[str] = None,
    ) -> dict:
        payload = {
            "version": self._version or FALLBACK_VERSION,
            "input": {"image": image_data_uri, "scale": scale, "face_enhance": face_enhance},
        }
        if webhook:
            payload["webhook"] = webhook
            payload["webhook_events_filter"] = ["completed"]
        try:
            r = await self.client.post(f"{API}/predictions", headers=self.headers, json=payload)
        except httpx.HTTPError as exc:
            raise ReplicateError(str(exc)) from exc
        if r.status_code >= 300:
            raise ReplicateError(f"replicate {r.status_code}: {r.text[:300]}")
        return r.json()

    async def get_prediction(self, prediction_id: str) -> dict:
        r = await self.client.get(f"{API}/predictions/{prediction_id}", headers=self.headers)
        if r.status_code >= 300:
            raise ReplicateError(f"replicate {r.status_code}: {r.text[:300]}")
        return r.json()


def to_data_uri(data: bytes, content_type: str) -> str:
    return f"data:{content_type};base64,{base64.b64encode(data).decode()}"
