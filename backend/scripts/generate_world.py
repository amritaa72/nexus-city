"""Regenerate every universe's dataset and the 7-day Big Data history (deterministic, seed 42)."""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config as C  # noqa: E402
from app.analytics.bigdata import generate_history  # noqa: E402
from app.world.generator import generate_all  # noqa: E402
from app.world.state import UniverseState  # noqa: E402

if __name__ == "__main__":
    m = generate_all()
    print(json.dumps({u: {k: v for k, v in d.items() if k != "bounds_lonlat"} for u, d in m["universes"].items()}, indent=1))
    shutil.rmtree(C.HISTORY_DIR, ignore_errors=True)
    unis = {u["id"]: UniverseState(u, C.GENERATED_DIR) for u in C.UNIVERSES}
    counts = generate_history(unis)
    print("history rows:", sum(counts.values()), counts)
