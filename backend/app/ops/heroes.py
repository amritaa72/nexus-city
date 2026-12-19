"""Avengers Response Unit matching.

Heroes SUPPORT the emergency system (they clear roads, contain breaches,
restore power, speed up rescue). They do not replace shelters and supply.

Score(H, I) = 0.40*CapabilityMatch + 0.25*Mobility + 0.20*Availability + 0.15*Access
All factors are in [0, 1]. Hard filters: same universe (Doctor Strange-type
DIMENSIONAL heroes may cross via portals), available, not already assigned,
within deployment range. Illustrative values, not official Marvel stats.
"""
from __future__ import annotations

import math

from .. import config as C


def score(hero: dict, inc: dict, same_universe: bool) -> tuple[float, dict] | None:
    needs = C.EVENT_NEEDS[inc["event_type"]]
    caps = set(hero["capabilities"])
    match = len(caps & set(needs)) / len(needs)
    if match == 0:
        return None
    if hero["availability"] != "AVAILABLE" or hero["active_assignment_id"]:
        return None
    dist_km = math.hypot(hero["x"] - inc["x"], hero["y"] - inc["y"]) / 1000 if same_universe else 0.0
    if not same_universe and "DIMENSIONAL" not in caps:
        return None
    if dist_km > hero["deployment_range_km"]:
        return None
    mobility = min(hero["max_speed_kmh"] / 400.0, 1.0)
    access = 1.0 - dist_km / hero["deployment_range_km"]
    s = 0.40 * match + 0.25 * mobility + 0.20 * 1.0 + 0.15 * access
    if inc.get("trapped", 0) > 0 and caps & {"URBAN_RESCUE", "HEAVY_RESCUE", "AERIAL"}:
        s += 0.10  # people are trapped: prefer someone who can actually pull them out
    if not same_universe:
        s -= 0.15  # crossing realities costs time and portal capacity
    return round(s, 3), {"capability_match": round(match, 2), "mobility": round(mobility, 2),
                         "access": round(access, 2), "distance_km": round(dist_km, 2),
                         "matched": sorted(caps & set(needs))}


def recommend(multiverse, us) -> list[dict]:
    recs = []
    covered = {m["incident"] for m in us.hero_missions.values() if m["status"] != "COMPLETED"}
    for inc in us.incidents.values():
        if inc["status"] != "ACTIVE" or inc["event_id"] in covered:
            continue
        best = None
        for other in multiverse.universes.values():
            for h in other.heroes.values():
                r = score(h, inc, other.id == us.id)
                if r and (best is None or r[0] > best[0]):
                    best = (r[0], r[1], h, other.id)
        if best:
            s, why, h, huid = best
            recs.append({"incident": inc["event_id"], "hero_id": h["hero_id"], "hero_name": h["hero_name"],
                         "hero_universe": huid, "score": s, "factors": why,
                         "reason": f"{h['hero_name']} covers {', '.join(why['matched'])} for {inc['event_type']}"
                                   + ("" if huid == us.id else f" (via Sling Ring portal from {huid})")})
    return recs
