"""Fair distribution BETWEEN surviving universes (the part a single-city
plan misses). Universes with a stock surplus send relief through Sling Ring
portals to universes that cannot cover their own need.

Rule: a donor keeps 1.5x its current planned need plus a preparedness reserve
for 5% of its own population (it may be hit next). Surplus
is split between recipients by weighted max-min fairness (same water-filling
as inside a city), weighted by each recipient's vulnerable share. Each
transfer is capped by the portal's capacity, and every manifest is signed
and verified by the security gate before stock moves.
"""
from __future__ import annotations

from .. import config as C
from .allocation import PLANNED_RESOURCES, supply_points, water_fill

DONOR_BUFFER = 1.5
RESERVE_SHARE = 0.05        # donors keep supplies for 5% of their own population
PEOPLE_PER_TRANSFER = 1500  # Sling Ring portal throughput per transfer (assumption)


def universe_balance(us) -> dict:
    out = {}
    plan = us.plan.get("allocation_summary", {})
    for res in PLANNED_RESOURCES:
        s = plan.get(res, {})
        stock = sum(max(f["inventory"].get(res, {}).get("available", 0) - f["inventory"].get(res, {}).get("reserved", 0), 0)
                    for f in supply_points(us).values())
        # a donor keeps enough for its current guests AND a preparedness reserve for its own people
        rate = C.DEMAND_PER_PERSON_DAY.get(res, 0)
        reserve = RESERVE_SHARE * us.population * rate * C.PLANNING_HORIZON_DAYS
        out[res] = {"unmet": s.get("unmet", 0), "stock": stock,
                    "keep": DONOR_BUFFER * s.get("gross_need", 0) + reserve}
    return out


def plan_relief(mv) -> list[dict]:
    portals = [p for p in mv.portals if p["status"] == "OPEN" and p["trust_status"] == "VERIFIED"]
    bal = {uid: universe_balance(us) for uid, us in mv.universes.items()}
    recs = []
    for res in PLANNED_RESOURCES:
        surplus = {u: b[res]["stock"] - b[res]["keep"] for u, b in bal.items()
                   if b[res]["unmet"] == 0}
        surplus = {u: s for u, s in surplus.items() if s > 0}
        deficit = {u: b[res]["unmet"] for u, b in bal.items() if b[res]["unmet"] > 0}
        if not surplus or not deficit:
            continue
        weight = {u: 1.0 + mv.universes[u].vulnerable_share() for u in deficit}
        target = water_fill(deficit, weight, sum(surplus.values()))
        for dst, want in sorted(target.items(), key=lambda kv: -kv[1]):
            for p in sorted(portals, key=lambda p: p["travel_time_min"]):
                ends = {p["source_universe_id"], p["destination_universe_id"]}
                if dst not in ends:
                    continue
                src = (ends - {dst}).pop()
                if surplus.get(src, 0) <= 0 or want <= 0:
                    continue
                q = int(min(want, surplus[src], p["capacity_per_transfer"]))
                if q <= 0:
                    continue
                surplus[src] -= q
                want -= q
                recs.append({"portal_id": p["portal_id"], "from": src, "to": dst, "resource": res, "qty": q,
                             "eta_min": p["travel_time_min"],
                             "reason": f"{dst} short {int(deficit[dst])}; {src} has surplus above its own buffer and reserve"})
    # people who cannot be sheltered at home seek refuge in another universe
    for uid, us in mv.universes.items():
        stranded = us.plan.get("evac_summary", {}).get("unsheltered", 0)
        if stranded <= 0:
            continue
        hosts = []
        for p in portals:
            ends = {p["source_universe_id"], p["destination_universe_id"]}
            if uid not in ends:
                continue
            other = (ends - {uid}).pop()
            spare = mv.universes[other].plan.get("evac_summary", {}).get("spare_shelter", 0)
            if spare > 0 and not mv.universes[other].incidents_active():
                hosts.append((spare, other, p))
        for spare, other, p in sorted(hosts, key=lambda h: -h[0]):
            if stranded <= 0:
                break
            q = int(min(stranded, spare * 0.8, PEOPLE_PER_TRANSFER))
            if q <= 0:
                continue
            stranded -= q
            recs.append({"portal_id": p["portal_id"], "from": uid, "to": other, "resource": "PEOPLE", "qty": q,
                         "eta_min": p["travel_time_min"],
                         "reason": f"{uid} has no shelter space left; {other} is quiet with {spare:,} free places"})
    return recs
