"""Real spatial analysis: point-in-polygon, metric buffers, intersections.

All geometry here is in UTM metres, so a 0.5 km radius really is 500 m.
"""
from __future__ import annotations

from shapely.geometry import Point

from .. import config as C


def danger_zone(inc: dict):
    return Point(inc["x"], inc["y"]).buffer(inc["radius_km"] * 1000.0, quad_segs=24)


def intensity_at(inc: dict, geom) -> float:
    """Hazard intensity in [0, 1]: severity fading linearly to 0 at the zone edge."""
    r = inc["radius_km"] * 1000.0
    d = Point(inc["x"], inc["y"]).distance(geom)
    if d >= r:
        return 0.0
    return float(inc["severity"] * (1.0 - d / r))


def assess(us, inc: dict) -> dict:
    """Who and what does this incident touch? Uses intersections, not guesses."""
    zone = danger_zone(inc)
    exposed = vulnerable = 0.0
    cells = []
    for cid in us.cells_hit(zone):
        c = us.cells[cid]
        share = c["geom"].intersection(zone).area / c["geom"].area
        exposed += c["population"] * share
        vulnerable += c["vulnerable_population"] * share
        cells.append(cid)
    districts = sorted({us.cells[c]["district_id"] for c in cells} |
                       ({us.district_of(inc["x"], inc["y"])} - {None}))
    facilities = [fid for fid, f in us.facilities.items() if zone.covers(f["geom"])]
    roads = us.roads_hit(zone)
    return {"zone": zone, "exposed": int(exposed), "vulnerable": int(vulnerable), "cells": cells,
            "districts": districts, "facilities": facilities, "roads": roads,
            "casualties_est": int(exposed * C.CASUALTY_RATE * inc["severity"])}


# Explicit damage rules: (blocked threshold, damaged threshold) on intensity
ROAD_RULES = {
    "INFRASTRUCTURE_COLLAPSE": (0.25, 0.10),
    "DIMENSIONAL_BREACH": (0.60, 0.30),
    "ALIEN_INVASION": (0.65, 0.35),
    "PORTAL_FAILURE": (0.55, 0.30),
    "ENERGY_DISRUPTION": (2.0, 0.55),   # power cuts do not destroy roads, only slow them
}
FACILITY_RULES = {  # (offline threshold, degraded threshold)
    "INFRASTRUCTURE_COLLAPSE": (0.45, 0.20),
    "DIMENSIONAL_BREACH": (0.60, 0.30),
    "ALIEN_INVASION": (0.65, 0.35),
    "PORTAL_FAILURE": (0.60, 0.30),
    "ENERGY_DISRUPTION": (0.75, 0.20),
}


def apply_damage(us, inc: dict, impact: dict) -> dict:
    """Mutate road and facility status. Returns what changed (for rerouting)."""
    blocked_t, damaged_t = ROAD_RULES[inc["event_type"]]
    changed_roads = []
    for rid in impact["roads"]:
        r = us.roads[rid]
        i = intensity_at(inc, r["geom"])
        new = r["status"]
        if inc.get("target_road") == rid or i >= blocked_t:
            new = "BLOCKED"
        elif i >= damaged_t and r["status"] == "OPEN":
            new = "DAMAGED"
        if new != r["status"]:
            r["status"] = new
            changed_roads.append(rid)
    off_t, deg_t = FACILITY_RULES[inc["event_type"]]
    changed_fac = []
    for fid in impact["facilities"]:
        f = us.facilities[fid]
        i = intensity_at(inc, f["geom"])
        f["damage_level"] = round(max(f["damage_level"], i), 3)
        new = f["operational_status"]
        if i >= off_t:
            new = "OFFLINE"
        elif i >= deg_t and new == "OPERATIONAL":
            new = "DEGRADED"
        if new != f["operational_status"]:
            f["operational_status"] = new
            f["capacity"] = 0 if new == "OFFLINE" else int(f["base_capacity"] * (0.5 if new == "DEGRADED" else 1))
            changed_fac.append(fid)
    return {"roads": changed_roads, "facilities": changed_fac}


def refresh_hazard(us):
    """Recompute per-cell hazard intensity, safety class and road risk from accepted incidents."""
    active = [i for i in us.incidents.values() if i["status"] in ("ACTIVE", "CONTAINED")]
    for c in us.cells.values():
        c["intensity"] = max((intensity_at(i, c["geom"]) * (0.5 if i["status"] == "CONTAINED" else 1)
                              for i in active), default=0.0)
        if c["intensity"] >= C.EVACUATE_INTENSITY:
            c["status"] = "UNSAFE"
        elif c["intensity"] > 0.0:
            c["status"] = "CAUTION"
        else:
            c["status"] = "SAFE"
    for r in us.roads.values():
        risk = 0.0
        for i in active:
            infl = dict(i, radius_km=i["radius_km"] * 1.6)  # risk halo beyond the damage zone
            risk = max(risk, intensity_at(infl, r["geom"]))
        r["risk"] = round(min(risk, 1.0), 3)
