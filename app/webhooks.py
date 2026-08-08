import base64
import hashlib
import hmac
import time


def verify_signature(secret: str, headers, body: bytes, tolerance_seconds: int) -> bool:
    """Standard-webhooks (svix-style) verification used by Replicate.
    Empty secret => local dev, verification skipped."""
    if not secret:
        return True

    msg_id = headers.get("webhook-id")
    timestamp = headers.get("webhook-timestamp")
    signature_header = headers.get("webhook-signature")
    if not (msg_id and timestamp and signature_header):
        return False

    try:
        ts = int(timestamp)
    except ValueError:
        return False
    if abs(time.time() - ts) > tolerance_seconds:
        return False

    key_part = secret.split("_", 1)[1] if secret.startswith("whsec_") else secret
    try:
        key_bytes = base64.b64decode(key_part)
    except (ValueError, base64.binascii.Error):
        return False

    signed = f"{msg_id}.{timestamp}.{body.decode()}".encode()
    expected = base64.b64encode(hmac.new(key_bytes, signed, hashlib.sha256).digest()).decode()

    for part in signature_header.split():
        if "," in part:
            _, sig = part.split(",", 1)
            if hmac.compare_digest(sig, expected):
                return True
    return False
