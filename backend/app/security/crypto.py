"""Message authentication for S.H.I.E.L.D. data feeds.

Every source has its own key, derived from a master secret with HMAC
(a KDF in the HKDF style). Messages carry HMAC-SHA256 over canonical JSON.
A plain hash would only show that bytes changed; an HMAC also proves the
sender held the key, which is what stops a Skrull forging a report.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time

from .. import config as C


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()


def source_key(source_id: str) -> bytes:
    return hmac.new(C.MASTER_SECRET.encode(), f"source-key:{source_id}".encode(), hashlib.sha256).digest()


def sign_bytes(key: bytes, data: bytes) -> str:
    return hmac.new(key, data, hashlib.sha256).hexdigest()


def envelope(source_id: str, kind: str, payload: dict, key: bytes | None = None, ts: float | None = None) -> dict:
    """Build a signed envelope. `key` can be overridden to simulate a forger."""
    body = {"source_id": source_id, "kind": kind, "payload": payload,
            "nonce": secrets.token_hex(12), "ts": ts if ts is not None else time.time()}
    body["signature"] = sign_bytes(key or source_key(source_id), canonical(body))
    return body


def verify(env: dict) -> bool:
    body = {k: v for k, v in env.items() if k != "signature"}
    expected = sign_bytes(source_key(env["source_id"]), canonical(body))
    return hmac.compare_digest(expected, str(env.get("signature", "")))
