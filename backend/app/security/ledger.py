"""Tamper-evident audit ledger (hash chain + HMAC).

entry_hash[n] = HMAC(audit_key, entry_hash[n-1] || canonical(entry[n]))
Changing, deleting or reordering any past entry breaks every hash after it,
so a HYDRA insider cannot quietly rewrite history.
"""
from __future__ import annotations

import time

from .. import config as C
from .crypto import canonical, sign_bytes

GENESIS = "0" * 64


class Ledger:
    def __init__(self):
        self.entries: list[dict] = []
        self.key = C.AUDIT_SECRET.encode()

    def append(self, **fields) -> dict:
        prev = self.entries[-1]["hash"] if self.entries else GENESIS
        entry = {"seq": len(self.entries), "wall_ts": round(time.time(), 3), **fields, "prev_hash": prev}
        entry["hash"] = sign_bytes(self.key, prev.encode() + canonical({k: v for k, v in entry.items() if k != "hash"}))
        self.entries.append(entry)
        return entry

    def verify(self) -> dict:
        prev = GENESIS
        for e in self.entries:
            body = {k: v for k, v in e.items() if k != "hash"}
            if e["prev_hash"] != prev or sign_bytes(self.key, prev.encode() + canonical(body)) != e["hash"]:
                return {"intact": False, "broken_at": e["seq"], "length": len(self.entries)}
            prev = e["hash"]
        return {"intact": True, "broken_at": None, "length": len(self.entries)}

    def tail(self, n: int = 40) -> list[dict]:
        return self.entries[-n:]
