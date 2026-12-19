"""Nick Fury's resource allocator: efficient AND fair.

For each resource separately (units are never mixed):
1. Net demand per destination = people * rate * horizon - stock on hand - stock in transit.
2. Supply = trusted available stock minus reservations, only at working
   depots outside heavy danger.
3. If supply < demand, split by WEIGHTED MAX-MIN FAIRNESS (water-filling):
   find level t with sum_j min(d_j, w_j * t) = S. Nobody gets more than they
   need, and the worst-off destination is raised as far as stock allows.
   Weights favour hospitals and vulnerable evacuees (documented rule).
4. Each allocation is sourced from the cheapest reachable depots by
   threat-aware road cost (efficiency), never from depots that cannot reach it.
Constraints hold by construction: sum_j x[i,j] <= supply[i], sum_i x[i,j] <= d[j].
Unmet demand is reported, and fairness is measured with Jain's index.
"""
from __future__ import annotations

import math

from .. import config as C
from ..routing.router import costs_from, route
from .evacuation import hazard_at

PLANNED_RESOURCES = ("WATER", "FOOD", "MEDICAL_KITS", "MEDICINES")
DEST_TYPES = ("SHELTER", "HOSPITAL", "MEDICAL_CENTRE")
SOURCE_TYPES = ("WAREHOUSE", "EMERGENCY_STATION")
ZERO_HOUR_BOOST = 2.0  # facilities absorbing a collapsed sanctuary's people are raised first (overcrowding)


def water_fill(demand: dict, weight: dict, supply: float) -> dict:
    """Weighted max-min fair split. Exact, via sorting breakpoints d_j / w_j."""
    total = sum(demand.values())
    if supply >= total:
        return dict(demand)
    alloc = {}
    active = sorted(demand, key=lambda j: demand[j] / weight[j])
    remaining = supply
    while active:
        wsum = sum(weight[j] for j in active)
        t = remaining / wsum
        j = active[0]
        if demand[j] <= weight[j] * t:  # j saturates before level t
            alloc[j] = demand[j]
            remaining -= demand[j]
            active.pop(0)
        else:
            for k in active:
                alloc[k] = weight[k] * t
            break
    return alloc


def jain(values: list[float]) -> float:
    if not values:
        return 1.0
    s, sq = sum(values), sum(v * v for v in values)
    return round((s * s) / (len(values) * sq), 3) if sq > 0 else 1.0


def destinations(us) -> dict:
    incoming = {}
    for e in us.evacuations.values():
        if e["status"] != "COMPLETED":
            incoming[e["dest"]] = incoming.get(e["dest"], 0) + e["people"]
    for fid, n in getattr(us, "zh_reserved", {}).items():  # Zero Hour arrivals already count as demand
        incoming[fid] = incoming.get(fid, 0) + n
    out = {}
    for fid, f in us.facilities.items():
        if f["facility_type"] not in DEST_TYPES or f["operational_status"] == "OFFLINE":
            continue
        people = f["current_occupancy"] + incoming.get(fid, 0)
        if people <= 0:
            continue
        hospital = f["facility_type"] != "SHELTER"
        vshare = 1.0 if hospital else min(f.get("vulnerable_in", 0) / max(people, 1), 1.0)
        out[fid] = {"people": people, "hospital": hospital, "vshare": vshare,
                    "zero_hour": fid in getattr(us, "zh_priority", set())}
    return out


def in_transit(us) -> dict:
    t = {}
    for s in us.shipments.values():
        if s["status"] != "COMPLETED":
            t[(s["dest"], s["resource"])] = t.get((s["dest"], s["resource"]), 0) + s["qty"]
    return t


def supply_points(us) -> dict:
    out = {}
    for fid, f in us.facilities.items():
        if f["facility_type"] not in SOURCE_TYPES or f["operational_status"] == "OFFLINE":
            continue
        if hazard_at(us, f["geom"]) > 0.3:
            continue
        out[fid] = f
    return out


def plan_allocation(us) -> dict:
    dests = destinations(us)
    transit = in_transit(us)
    sources = supply_points(us)
    src_costs = {}  # destination -> cost to every node
    for fid in dests:
        src_costs[fid] = costs_from(us, us.facilities[fid]["node_id"])
    items, summary = [], {}
    for res in PLANNED_RESOURCES:
        rate_s, rate_h = C.DEMAND_PER_PERSON_DAY.get(res, 0), C.DEMAND_PER_PATIENT_DAY.get(res, 0)
        need, demand, weight = {}, {}, {}
        for fid, d in dests.items():
            rate = rate_h if d["hospital"] else rate_s
            total_need = d["people"] * rate * C.PLANNING_HORIZON_DAYS
            have = us.facilities[fid]["inventory"].get(res, {}).get("available", 0.0) + transit.get((fid, res), 0)
            need[fid] = total_need
            net = max(total_need - have, 0.0)
            if net >= 1:
                demand[fid] = net
                weight[fid] = (3.0 if d["hospital"] and res in ("MEDICAL_KITS", "MEDICINES") else 1.0) \
                    + C.VULNERABLE_WEIGHT * d["vshare"] + (ZERO_HOUR_BOOST if d["zero_hour"] else 0.0)
        stock = {sid: max(s["inventory"].get(res, {}).get("available", 0) - s["inventory"].get(res, {}).get("reserved", 0), 0)
                 for sid, s in sources.items()}
        reachable = {j for j in demand if any(us.facilities[s]["node_id"] in src_costs[j] and stock[s] > 0 for s in stock)}
        supply_total = sum(stock.values())
        target = water_fill({j: demand[j] for j in reachable}, weight, supply_total) if reachable else {}
        allocated = {}
        # source each target from cheapest reachable depots, most-favoured destinations first
        for j in sorted(target, key=lambda j: -weight[j]):
            want = round(target[j])
            for cost, s in sorted((src_costs[j][us.facilities[s]["node_id"]], s) for s in stock
                                  if us.facilities[s]["node_id"] in src_costs[j] and stock[s] > 0):
                if want <= 0:
                    break
                q = min(want, math.floor(stock[s]))
                if q <= 0:
                    continue
                r = route(us, us.facilities[s]["node_id"], us.facilities[j]["node_id"])
                if r is None:
                    continue
                stock[s] -= q
                want -= q
                allocated[j] = allocated.get(j, 0) + q
                items.append({"source": s, "dest": j, "resource": res, "qty": int(q),
                              "unit": C.RESOURCE_UNITS[res], "route": r,
                              "reason": f"weight {weight[j]:.2f}; cheapest reachable depot "
                                        f"({r['travel_min']:.1f} min, risk {r['max_risk']:.2f})"})
        total_demand = sum(demand.values())
        got = sum(allocated.values())
        coverage = []
        for fid in need:
            if need[fid] <= 0:
                continue
            have = us.facilities[fid]["inventory"].get(res, {}).get("available", 0.0) + transit.get((fid, res), 0)
            got_j = have + allocated.get(fid, 0)
            coverage.append(1.0 if need[fid] - got_j < 1 else min(got_j / need[fid], 1.0))
        summary[res] = {
            "unit": C.RESOURCE_UNITS[res], "net_demand": int(total_demand), "gross_need": int(sum(need.values())), "supply": int(supply_total),
            "allocated": int(got), "unmet": int(max(total_demand - got, 0)),
            "unreachable_destinations": sorted(set(demand) - reachable),
            "min_coverage": round(min(coverage), 3) if coverage else 1.0,
            "short": bool(total_demand - got > max(0.01 * total_demand, 10)),
            "jain_fairness": jain(coverage),
        }
    return {"items": items, "summary": summary}
