"""Fingerprint of the trusted state the allocator reads (used to prove attacks changed nothing)."""
from __future__ import annotations

import hashlib
import json


def allocation_fingerprint(us) -> str:
    snap = {fid: [f["capacity"], f["operational_status"],
                  {r: round(v["available"], 3) for r, v in sorted(f["inventory"].items())}]
            for fid, f in sorted(us.facilities.items())}
    snap["incidents"] = sorted(us.incidents)
    return hashlib.sha256(json.dumps(snap, sort_keys=True).encode()).hexdigest()
