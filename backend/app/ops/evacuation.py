"""Captain America's evacuation planner.

Triage rule (documented, transparent):
  priority = hazard_intensity * (1 + VULNERABLE_WEIGHT * vulnerable_share)
Worst hazard first, vulnerable residents counted extra. Each cell goes to
the cheapest reachable SAFE shelter by threat-aware road cost, splitting
across shelters when one fills. People who cannot be sheltered locally are
reported, never hidden: they become portal evacuation candidates.
"""
from __future__ import annotations

import math

from .. import config as C
from ..gis.spatial import intensity_at
from ..routing.router import costs_from, route


def hazard_at(us, geom) -> float:
    return max((intensity_at(i, geom) for i in us.incidents.values() if i["status"] in ("ACTIVE", "CONTAINED")),
               default=0.0)


def safe_shelters(us) -> dict:
    """Shelters that are working, outside every danger zone, with room left."""
    incoming = {}
    for e in us.evacuations.values():
        if e["status"] != "COMPLETED" and e["kind"] == "SHELTER":
            incoming[e["dest"]] = incoming.get(e["dest"], 0) + e["people"]
    for fid, n in getattr(us, "zh_reserved", {}).items():  # Zero Hour books its places first
        incoming[fid] = incoming.get(fid, 0) + n
    out = {}
    for fid, f in us.facilities.items():
        if f["facility_type"] != "SHELTER" or f["operational_status"] == "OFFLINE":
            continue
        if hazard_at(us, f["geom"]) > 0.05:
            continue
        room = f["capacity"] - f["current_occupancy"] - incoming.get(fid, 0)
        if room > 0:
            out[fid] = room
    return out


def free_beds(us) -> dict:
    incoming = {}
    for e in us.evacuations.values():
        if e["status"] != "COMPLETED" and e["kind"] == "MEDEVAC":
            incoming[e["dest"]] = incoming.get(e["dest"], 0) + e["people"]
    for fid, n in getattr(us, "zh_reserved", {}).items():
        incoming[fid] = incoming.get(fid, 0) + n
    out = {}
    for fid, f in us.facilities.items():
        if f["facility_type"] not in ("HOSPITAL", "MEDICAL_CENTRE") or f["operational_status"] == "OFFLINE":
            continue
        if hazard_at(us, f["geom"]) > 0.3:
            continue
        beds = f["capacity"] - f["current_occupancy"] - incoming.get(fid, 0)
        if beds > 0:
            out[fid] = beds
    return out


def committed_out(us) -> dict:
    out = {}
    for e in us.evacuations.values():
        if e["status"] != "COMPLETED":
            out[e["origin"]] = out.get(e["origin"], 0) + e["people"]
    return out


def plan_evacuation(us) -> dict:
    rooms = safe_shelters(us)
    shelter_costs = {fid: costs_from(us, us.facilities[fid]["node_id"]) for fid in rooms}
    moving = committed_out(us)
    queue = []
    for cid, c in us.cells.items():
        if c["status"] != "UNSAFE":
            continue
        left = c["population"] - moving.get(cid, 0)
        if left <= 0:
            continue
        vshare = c["vulnerable_population"] / max(c["population"], 1)
        prio = c["intensity"] * (1 + C.VULNERABLE_WEIGHT * vshare)
        queue.append((prio, left, cid, vshare))
    queue.sort(key=lambda q: (-q[0], -q[1]))

    items, unsheltered, unreachable = [], 0, 0
    for rank, (prio, left, cid, vshare) in enumerate(queue, 1):
        c = us.cells[cid]
        options = sorted((shelter_costs[f][c["node_id"]], f) for f in rooms
                         if rooms[f] > 0 and c["node_id"] in shelter_costs[f])
        if not options and any(rooms[f] > 0 for f in rooms):
            unreachable += left
        for cost, fid in options:
            if left <= 0:
                break
            n = min(left, rooms[fid])
            r = route(us, c["node_id"], us.facilities[fid]["node_id"])
            if r is None:
                continue
            rooms[fid] -= n
            left -= n
            fast = route(us, c["node_id"], us.facilities[fid]["node_id"], avoid_risk=False)
            items.append({"kind": "SHELTER", "origin": cid, "dest": fid, "people": int(n), "fastest": fast,
                          "vulnerable": int(n * vshare), "priority": round(prio, 3), "rank": rank,
                          "route": r, "reason": f"hazard {c['intensity']:.2f}, {vshare:.0%} vulnerable, "
                                                f"{r['travel_min']:.1f} min to {us.facilities[fid]['facility_name']}"})
        unsheltered += max(left, 0)

    # casualties -> hospital beds (medevac), nearest reachable first
    beds = free_beds(us)
    bed_costs = {fid: costs_from(us, us.facilities[fid]["node_id"]) for fid in beds}
    for inc in us.incidents.values():
        need = inc.get("casualties_pending", 0)
        if need <= 0 or inc["status"] == "RESOLVED":
            continue
        node = us.nearest_node(inc["x"], inc["y"])
        for cost, fid in sorted((bed_costs[f][node], f) for f in beds if node in bed_costs[f]):
            if need <= 0:
                break
            n = min(need, beds[fid])
            if n <= 0:
                continue
            r = route(us, node, us.facilities[fid]["node_id"])
            if r is None:
                continue
            beds[fid] -= n
            need -= n
            origin = max(inc["impact_cells"], key=lambda k: us.cells[k]["population"]) if inc["impact_cells"] else None
            items.append({"kind": "MEDEVAC", "origin": origin, "incident": inc["event_id"], "dest": fid,
                          "people": int(n), "vulnerable": int(n), "priority": 9.0, "rank": 0, "route": r,
                          "reason": f"{n} casualties from {inc['event_id']} to {us.facilities[fid]['facility_name']}"})
    unmet_beds = sum(max(i.get("casualties_pending", 0), 0) for i in us.incidents.values()) - \
        sum(i["people"] for i in items if i["kind"] == "MEDEVAC")
    return {"items": items, "unsheltered": int(unsheltered), "unreachable": int(unreachable),
            "unmet_beds": int(max(unmet_beds, 0)), "spare_shelter": int(sum(safe_shelters(us).values()))}


def eta_ticks(item: dict) -> int:
    load_min = item["people"] / 40.0  # boarding throughput assumption: 40 people per minute (buses)
    return max(1, math.ceil((item["route"]["travel_min"] + load_min) / C.SIM_MINUTES_PER_TICK))
