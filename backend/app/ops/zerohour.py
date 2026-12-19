"""ZERO HOUR: the collapse of a primary sanctuary (Problem Statement 02 crisis).

A designated sanctuary suddenly becomes unsafe. Everyone inside is displaced,
total safe capacity drops, and the plans that relied on it are no longer valid.
Zero Hour is a priority operation that runs ALONGSIDE normal operations:

1. Mark the sanctuary unsafe. It goes through the same signed, sensor-checked
   incident pipeline as every other event, so the danger zone, road damage and
   rerouting of normal convoys all happen automatically.
2. Triage every displaced person (START triage, the method field medics use):
   RED = immediate (e.g. severe head injury), YELLOW = urgent but stable,
   GREEN = healthy enough to be re-sheltered.
3. Hospital beds go by priority, not by arrival: the most critical patient gets
   the nearest trauma bed first. RED patients need a full HOSPITAL; YELLOW can
   use a medical centre. When the nearest hospital fills (e.g. 23 beds), the
   rest go to the next nearest by road time. Nobody is placed over capacity:
   anyone left over is reported as unmet need.
4. GREEN people go to the nearest SAFE shelter with room.
5. Transport is planned as real vehicle trips. A car with S seats carries S-1
   passengers (one seat is the driver). Vehicles shuttle: load, drive, unload,
   drive back for the next group. A car with spare seats picks up stranded
   people found on (or just off) its route. Critical patients ride alone in an
   ambulance with a paramedic.
6. Every trip order is sent to its driver as a signed message (HMAC-SHA256) and
   written to the tamper-evident audit ledger, so a spoofed order is detectable.
7. Zero Hour reserves its beds and shelter places first; normal planning sees
   only what is left, so both run in parallel without double-booking.
"""
from __future__ import annotations

import heapq
import math
import random

from .. import config as C
from ..routing.router import costs_from, route
from ..security.crypto import envelope, verify
from .evacuation import free_beds, hazard_at, safe_shelters

# (condition, triage, severity 0-10, can sit in a car, needs a full hospital)
RED_CONDITIONS = [
    ("Chest trauma, laboured breathing", 9.5),
    ("Internal bleeding", 9.3),
    ("Crush injury from debris", 9.0),
    ("Spinal injury", 8.8),
    ("Severe burns", 8.5),
]
YELLOW_CONDITIONS = [  # (condition, severity, seated_ok)
    ("Open fracture", 6.5, False),
    ("Closed leg fracture", 5.8, False),
    ("Dust and smoke inhalation", 5.2, True),
    ("Concussion, conscious", 5.0, True),
    ("Deep laceration", 4.5, True),
    ("Dislocated shoulder", 4.0, True),
]
GREEN_CONDITIONS = [("Unhurt", 0.0), ("Minor cuts and bruises", 1.0)]
RED_SHARE = 0.18  # share of injured who are critical in a structural collapse

DRIVERS = ["Happy Hogan", "Sharon Carter", "Melinda May", "Jimmy Woo", "Daisy Johnson", "Ganke Lee",
           "Phil Coulson", "Maria Hill", "Ned Leeds", "Yuri Watanabe"]
MEDICS = ["Claire Temple", "Dr. Christine Palmer", "Linda Carter (Night Nurse)", "Dr. Cho",
          "Dr. Bruce Banner", "Dr. Stephen Strange"]

LOAD_MIN = {"CAR": 1.5, "AMBULANCE": 4.0}   # boarding a car vs loading a stretcher
UNLOAD_MIN = {"CAR": 1.0, "AMBULANCE": 3.0}
DETOUR_LIMIT_MIN = 3.0
MOBILISE_MIN = {"CAR": 4.0, "AMBULANCE": 3.0}  # time to call, brief and start a vehicle at Zero Hour                       # max extra driving a car accepts to collect stranded people

DEFAULTS = {"people": 100, "healthy": 23, "cars": 4, "car_seats": 4, "ambulances": 4, "stretchers": 2,
            "nearest_hospital_beds": 23, "stranded": True}


def priority(p: dict) -> float:
    """Triage priority: RED before YELLOW before GREEN, then severity, then age vulnerability."""
    base = {"RED": 200, "YELLOW": 100, "GREEN": 0}[p["triage"]]
    vuln = 0.5 if (p["age"] < 12 or p["age"] > 70) else 0.0
    return base + p["severity"] * 10 + vuln


def make_roster(n: int, healthy: int, seed: int) -> list[dict]:
    """Displaced people at the moment of collapse. One severe head injury is always present (the brief's example)."""
    rng = random.Random(seed)
    healthy = max(0, min(healthy, n))
    injured = n - healthy
    red = min(injured, max(1, round(injured * RED_SHARE))) if injured else 0
    out = []
    for i in range(n):
        age = int(min(90, max(1, rng.gauss(38, 20))))
        if i < red:
            cond, sev = ("Severe head injury", 10.0) if i == 0 else rng.choice(RED_CONDITIONS)
            p = {"triage": "RED", "condition": cond, "severity": sev, "seated": False, "needs": "HOSPITAL"}
        elif i < injured:
            cond, sev, seated = rng.choice(YELLOW_CONDITIONS)
            p = {"triage": "YELLOW", "condition": cond, "severity": sev, "seated": seated, "needs": "ANY"}
        else:
            cond, sev = rng.choice(GREEN_CONDITIONS)
            p = {"triage": "GREEN", "condition": cond, "severity": sev, "seated": True, "needs": "SHELTER"}
        out.append({**p, "age": age})
    rng.shuffle(out)  # arrival order at the triage point is random, not by severity
    for i, p in enumerate(out, 1):
        p["id"], p["status"] = f"P-{i:03d}", "NEW"
    return out


class Routes:
    """Small cache over threat-aware routing."""

    def __init__(self, us):
        self.us, self.cache = us, {}

    def get(self, a, b):
        if a == b:
            return {"nodes": [a], "roads": [], "travel_min": 0.0, "max_risk": 0.0}
        k = (a, b)
        if k not in self.cache:
            self.cache[k] = route(self.us, a, b)
        return self.cache[k]

    def tt(self, a, b):
        r = self.get(a, b)
        return math.inf if r is None else r["travel_min"]


def _edge_times(us, nodes):
    from ..routing.router import edge_tt
    return [edge_tt(us.roads[us.graph[u][v]["road_id"]]) for u, v in zip(nodes, nodes[1:])]


def _track(us, legs, t0):
    """Time-stamped polyline [[minute, x, y], ...] for animating a vehicle along its whole trip."""
    out, t = [], t0
    for kind, nodes, dwell in legs:
        if not out:
            x, y = us.node_xy[nodes[0]]
            out.append([round(t, 2), round(x - C.ANCHOR_E, 1), round(y - C.ANCHOR_N, 1)])
        for n, dt in zip(nodes[1:], _edge_times(us, nodes)):
            t += dt
            x, y = us.node_xy[n]
            out.append([round(t, 2), round(x - C.ANCHOR_E, 1), round(y - C.ANCHOR_N, 1)])
        if dwell:
            t += dwell
            out.append([round(t, 2), out[-1][1], out[-1][2]])
    return out, t


def _via(us, nodes):
    """Plain-language description of a route for the driver: districts in order and any bridge."""
    seen, bridges = [], []
    for u, v in zip(nodes, nodes[1:]):
        if u == v:
            continue
        r = us.roads[us.graph[u][v]["road_id"]]
        d = us.districts[r["district_id"]]["district_name"] if r["district_id"] in us.districts else None
        if d and (not seen or seen[-1] != d):
            seen.append(d)
        if r["road_type"] == "bridge" and r["name"] not in bridges:
            bridges.append(r["name"])
    s = " -> ".join(seen) if seen else "local streets"
    return s + (f", crossing {', '.join(bridges)}" if bridges else "")


def assign_destinations(us, site_node, people, beds, rooms, R, order="TRIAGE"):
    """Hospital beds by priority (or arrival order for the FIFO baseline); shelter places for GREEN."""
    queue = sorted(people, key=lambda p: -priority(p)) if order == "TRIAGE" else sorted(people, key=lambda p: p["id"])
    for p in queue:
        p["dest"] = None
        if p["triage"] == "GREEN":
            opts = [(R.tt(site_node, us.facilities[f]["node_id"]), f) for f in rooms if rooms[f] > 0]
        else:
            ok = ("HOSPITAL",) if p["needs"] == "HOSPITAL" else ("HOSPITAL", "MEDICAL_CENTRE")
            opts = [(R.tt(site_node, us.facilities[f]["node_id"]), f) for f in beds
                    if beds[f] > 0 and us.facilities[f]["facility_type"] in ok]
        opts = [o for o in opts if o[0] < math.inf]
        if not opts:
            p["status"] = "UNMET_NO_SHELTER" if p["triage"] == "GREEN" else "UNMET_NO_BED"
            continue
        t, f = min(opts)
        (rooms if p["triage"] == "GREEN" else beds)[f] -= 1
        p["dest"], p["status"], p["direct_min"] = f, "WAITING", round(t, 1)
    return queue


def schedule(us, site_node, base_node, people, stranded, rooms, fleet, R, order="TRIAGE", ready=None):
    """List-scheduling of vehicle trips. Returns trips; mutates people/stranded with vehicle, pickup and arrival."""
    pr = (lambda p: -priority(p)) if order == "TRIAGE" else (lambda p: int(p["id"][2:]))
    waiting = sorted([p for p in people if p["status"] == "WAITING"], key=pr)
    red = [p for p in waiting if p["triage"] == "RED"]
    lying = [p for p in waiting if p["triage"] == "YELLOW" and not p["seated"]]
    seated = [p for p in waiting if p["triage"] == "YELLOW" and p["seated"]]
    green = [p for p in waiting if p["triage"] == "GREEN"]
    open_groups = [g for g in stranded if g["status"] == "STRANDED"]
    trips, heap = [], []
    to_site = R.tt(base_node, site_node)
    for v in fleet:
        start = (ready or {}).get(v["id"], MOBILISE_MIN[v["type"]] + to_site)
        heapq.heappush(heap, (start, v["seq"], v))

    def take_same(q, first, cap):
        group = [first]
        for p in list(q):
            if len(group) >= cap:
                break
            if p["dest"] == first["dest"]:
                group.append(p)
        for p in group[1:]:
            q.remove(p)
        return group

    while heap:
        t, _, v = heapq.heappop(heap)
        load, stops = [], []
        if v["type"] == "AMBULANCE":
            if red:
                load = [red.pop(0)]                       # critical patients ride alone with the medic
            elif lying:
                load = take_same(lying, lying.pop(0), v["cap"])
            elif seated:
                load = take_same(seated, seated.pop(0), v["cap"])
        else:
            if green:
                load = take_same(green, green.pop(0), v["cap"])
            elif seated:
                load = take_same(seated, seated.pop(0), v["cap"])
        dest = load[0]["dest"] if load else None
        # a car with spare seats collects stranded people on (or just off) its way
        if v["type"] == "CAR":
            spare = v["cap"] - len(load)
            for g in sorted(open_groups, key=lambda g: R.tt(site_node, g["node"])):
                if spare < g["people"]:
                    continue
                if dest is None:  # dedicated pickup run: take them to the nearest shelter with room
                    opts = [(R.tt(g["node"], us.facilities[f]["node_id"]), f) for f in rooms if rooms[f] >= g["people"]]
                    if not opts or min(opts)[0] == math.inf:
                        continue
                    dest = min(opts)[1]
                if dest not in rooms or rooms[dest] < g["people"]:
                    continue
                last = stops[-1]["node"] if stops else site_node
                dnode = us.facilities[dest]["node_id"]
                detour = R.tt(last, g["node"]) + R.tt(g["node"], dnode) - R.tt(last, dnode)
                if load and detour > DETOUR_LIMIT_MIN:
                    continue
                rooms[dest] -= g["people"]
                spare -= g["people"]
                g["status"], g["vehicle"], g["dest"] = "PICKED_UP", v["id"], dest
                g["on_the_way"] = bool(load)
                g["detour_min"] = round(max(detour, 0), 1)
                stops.append(g)
                open_groups.remove(g)
        if dest is None:
            continue  # nothing left for this vehicle
        v["trips"] += 1
        dnode = us.facilities[dest]["node_id"]
        legs, nodes_from = [], site_node
        dwell0 = LOAD_MIN[v["type"]] if load else 0.0
        legs.append(("load", [site_node], dwell0))
        for g in stops:
            r = R.get(nodes_from, g["node"])
            legs.append(("pickup", r["nodes"], 1.0))
            nodes_from = g["node"]
        r_out = R.get(nodes_from, dnode)
        legs.append(("deliver", r_out["nodes"], UNLOAD_MIN[v["type"]]))
        track, t_done = _track(us, legs, t)
        arrive = t_done - UNLOAD_MIN[v["type"]]
        back = R.get(dnode, site_node)
        more = bool(red or lying or seated or (green and v["type"] == "CAR") or (open_groups and v["type"] == "CAR"))
        if more and back:
            track2, t_back = _track(us, [("return", back["nodes"], 0.0)], t_done)
            track += track2[1:]
        else:
            t_back = None
        out_nodes = [n for _, ns, _ in legs for n in ns]
        all_nodes = out_nodes + (back["nodes"] if (back and t_back) else [])
        roads = [us.graph[a][b]["road_id"] for a, b in zip(all_nodes, all_nodes[1:]) if a != b]
        trip = {"trip_id": f"{v['id']}-T{v['trips']}", "vehicle": v["id"], "type": v["type"], "crew": v["crew"],
                "n": v["trips"], "depart": round(t, 1), "arrive": round(arrive, 1),
                "back": round(t_back, 1) if t_back else None, "dest": dest,
                "people": [p["id"] for p in load], "stops": [g["id"] for g in stops],
                "triage": sorted({p["triage"] for p in load}) or ["GREEN"],
                "via": _via(us, out_nodes), "track": track, "roads": roads,
                "travel_min": round(arrive - t - dwell0 - sum(1.0 for _ in stops), 1)}
        for p in load:
            p.update(vehicle=v["id"], trip=trip["trip_id"], pickup=round(t, 1), arrive=round(arrive, 1))
        for g in stops:
            g.update(trip=trip["trip_id"], arrive=round(arrive, 1))
        trips.append(trip)
        if t_back is not None:
            heapq.heappush(heap, (t_back, v["seq"], v))
    for g in open_groups:
        g["status"] = "UNMET_NO_TRANSPORT"
    return trips


def make_fleet(inp: dict) -> list[dict]:
    fleet, seq = [], 0
    for i in range(inp["ambulances"]):
        fleet.append({"id": f"AMB-{i + 1}", "type": "AMBULANCE", "cap": max(1, inp["stretchers"]),
                      "crew": MEDICS[i % len(MEDICS)], "seq": seq}); seq += 1
    for i in range(inp["cars"]):
        fleet.append({"id": f"CAR-{i + 1}", "type": "CAR", "cap": max(1, inp["car_seats"] - 1),
                      "crew": DRIVERS[i % len(DRIVERS)], "seq": seq}); seq += 1
    return fleet


def stranded_groups(us, site_node, toward_node, R, rng) -> list[dict]:
    """People stranded along the evacuation corridor (found by the cars on the way)."""
    r = R.get(site_node, toward_node)
    if r is None or len(r["nodes"]) < 5:
        return []
    nodes = r["nodes"]
    picks = [nodes[len(nodes) * 2 // 5], nodes[len(nodes) * 3 // 4]]
    # one group just off the corridor: a neighbour of a corridor node
    mid = nodes[len(nodes) // 2]
    off = [n for n in us.graph.neighbors(mid) if n not in nodes]
    if off:
        picks.append(off[0])
    out = []
    for k, n in enumerate(picks, 1):
        x, y = us.node_xy[n]
        out.append({"id": f"S-{k}", "node": n, "people": [1, 2, 2][k - 1], "status": "STRANDED",
                    "p": [round(x - C.ANCHOR_E, 1), round(y - C.ANCHOR_N, 1)],
                    "district": us.districts.get(us.district_of(x, y), {}).get("district_name", "")})
    return out


def run_plan(us, site_node, base_node, people, stranded, beds, rooms, inp, R, order="TRIAGE", ready=None,
             trip_counts=None):
    assign_destinations(us, site_node, [p for p in people if p["status"] in ("WAITING", "NEW")], beds, rooms, R, order)
    fleet = make_fleet(inp)
    for v in fleet:
        v["trips"] = (trip_counts or {}).get(v["id"], 0)
    trips = schedule(us, site_node, base_node, people, stranded, rooms, fleet, R, order, ready)
    return trips


def outcome(people, trips) -> dict:
    red = [p["arrive"] for p in people if p["triage"] == "RED" and p.get("arrive") is not None]
    head = next((p for p in people if p["condition"] == "Severe head injury"), None)
    done = [p["arrive"] for p in people if p.get("arrive") is not None]
    return {"red_avg_min": round(sum(red) / len(red), 1) if red else None,
            "red_worst_min": round(max(red), 1) if red else None,
            "head_injury_min": head.get("arrive") if head else None,
            "all_done_min": round(max(done), 1) if done else None,
            "trips": len(trips),
            "unmet": sum(1 for p in people if str(p["status"]).startswith("UNMET"))}


def sign_order(trip: dict, text: str, uid: str) -> dict:
    env = envelope("SHIELD-DISPATCH", "DISPATCH_ORDER",
                   {"universe_id": uid, "trip_id": trip["trip_id"], "vehicle": trip["vehicle"], "text": text})
    return {"signature": env["signature"][:16], "verified": verify(env), "nonce": env["nonce"]}


def order_text(us, trip: dict, people_by_id: dict, stranded_by_id: dict, clock) -> str:
    d = us.facilities[trip["dest"]]["facility_name"]
    who = [people_by_id[i] for i in trip["people"]]
    if trip["type"] == "AMBULANCE":
        what = "; ".join(f"{p['id']} {p['condition'].lower()} ({p['triage']})" for p in who)
        head = f"{trip['vehicle']} ({trip['crew']}): load {len(who)} stretcher patient{'s' if len(who) > 1 else ''}: {what}."
    else:
        tri = ", ".join(sorted({p["triage"] for p in who})) or "none"
        head = (f"{trip['vehicle']} (driver {trip['crew']}): board {len(who)} passenger{'s' if len(who) != 1 else ''} "
                f"[{tri}] {', '.join(p['id'] for p in who)}.") if who else \
            f"{trip['vehicle']} (driver {trip['crew']}): pickup run for stranded civilians."
    parts = [f"TRIP {trip['n']} | {clock(trip['depart'])} | {head}"]
    for sid in trip["stops"]:
        g = stranded_by_id[sid]
        parts.append(f"Stop on the way: collect {g['people']} stranded civilians at {g['district']} "
                     f"corner {g['node']} (+{g.get('detour_min', 0)} min).")
    parts.append(f"Drive via {trip['via']} to {d}. ETA {clock(trip['arrive'])}.")
    parts.append(f"Then return to the site for the next group (back {clock(trip['back'])})." if trip["back"]
                 else "Then stand down at the destination.")
    return " ".join(parts)


def plan_metrics(us) -> dict:
    """A snapshot of the universe plan, for the original-vs-revised comparison."""
    sh = [f for f in us.facilities.values() if f["facility_type"] == "SHELTER"
          and f["operational_status"] != "OFFLINE" and hazard_at(us, f["geom"]) <= 0.05]
    al = us.plan.get("allocation_summary", {})
    es = us.plan.get("evac_summary", {})
    return {"safe_shelters": len(sh), "safe_capacity": int(sum(f["capacity"] for f in sh)),
            "spare_places": int(sum(safe_shelters(us).values())), "free_beds": int(sum(free_beds(us).values())),
            "evac_moves": len(us.plan.get("evacuation", [])),
            "evac_people": int(sum(i["people"] for i in us.plan.get("evacuation", []))),
            "unsheltered": int(es.get("unsheltered", 0)), "unmet_beds": int(es.get("unmet_beds", 0)),
            "supply_runs": len(us.plan.get("allocation", [])),
            "resources": {r: {"min_coverage": s["min_coverage"], "jain": s["jain_fairness"], "unmet": s["unmet"],
                              "unit": s["unit"]} for r, s in al.items()}}


def nearest(us, node, types, R):
    opts = [(R.tt(node, f["node_id"]), fid) for fid, f in us.facilities.items()
            if f["facility_type"] in types and f["operational_status"] != "OFFLINE"]
    opts = [o for o in opts if o[0] < math.inf]
    return min(opts)[1] if opts else None


def pick_sanctuary(us) -> str | None:
    """The 'primary' sanctuary: the working shelter holding the most people (ties: biggest)."""
    sh = [(f["current_occupancy"], f["capacity"], fid) for fid, f in us.facilities.items()
          if f["facility_type"] == "SHELTER" and f["operational_status"] != "OFFLINE"]
    return max(sh)[2] if sh else None


def bed_and_room_pools(us):
    return free_beds(us), safe_shelters(us)


__all__ = ["DEFAULTS", "make_roster", "Routes", "run_plan", "outcome", "sign_order", "order_text", "plan_metrics",
           "nearest", "pick_sanctuary", "stranded_groups", "bed_and_room_pools", "costs_from"]
