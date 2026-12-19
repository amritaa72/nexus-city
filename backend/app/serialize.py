"""Turn the in-memory world into compact JSON for the command dashboard."""
from __future__ import annotations

import json

from . import config as C
from .geo import lonlat_to_xy, xy_to_lonlat


def _ll(us, nodes):
    return [us.node_ll[n] for n in nodes]


def L(x, y):
    """Local scene coordinates in metres from the city's south-west anchor (for the 3D view)."""
    return [round(x - C.ANCHOR_E, 1), round(y - C.ANCHOR_N, 1)]


def _lx(us, nodes):
    return [L(*us.node_xy[n]) for n in nodes]


def scene(mv, uid: str) -> dict:
    us = mv.universes[uid]
    ring = lambda g: [L(x, y) for x, y in g.exterior.coords]
    return {"universe": next(u for u in C.UNIVERSES if u["id"] == uid),
            "boundary": ring(us.boundary), "river": ring(us.river),
            "districts": [{"id": k, "name": d["district_name"], "ring": ring(d["geom"]),
                           "center": L(d["geom"].centroid.x, d["geom"].centroid.y)} for k, d in us.districts.items()],
            "cells": [{"id": k, "d": c["district_id"], "ring": ring(c["geom"]), "pop": c["base_population"],
                       "area": round(c["geom"].area)} for k, c in us.cells.items()],
            "roads": [{"id": k, "a": L(*r["geom"].coords[0]), "b": L(*r["geom"].coords[-1]), "t": r["road_type"],
                       "name": r["name"]} for k, r in us.roads.items()],
            "facilities": [{"id": k, "name": f["facility_name"], "type": f["facility_type"], "d": f["district_id"],
                            "p": L(f["x"], f["y"])} for k, f in us.facilities.items()]}


def _pt(x, y):
    lon, lat = xy_to_lonlat(x, y)
    return [round(lat, 6), round(lon, 6)]


def static_layers(mv, uid: str) -> dict:
    d = mv.data_dir / uid
    load = lambda n: json.loads((d / n).read_text())
    return {"universe": next(u for u in C.UNIVERSES if u["id"] == uid),
            "boundary": load("city_boundary.geojson"), "river": load("river.geojson"),
            "districts": load("districts.geojson"), "roads": load("roads.geojson"),
            "cells": load("population_grids.geojson"), "facilities": load("facilities.geojson")}


def multiverse_summary(mv) -> dict:
    out = []
    for u in C.UNIVERSES:
        us = mv.universes[u["id"]]
        st = mv.stability(u["id"])
        es = us.plan.get("evac_summary", {})
        short = {r: s["unmet"] for r, s in us.plan["allocation_summary"].items() if s["short"]}
        out.append({**u, **st, "population": us.population,
                    "evacuated": int(sum(c["evacuated"] for c in us.cells.values())),
                    "unsheltered": es.get("unsheltered", 0), "spare_shelter": es.get("spare_shelter", 0),
                    "shortages": short, "version": us.version})
    return {"tick": mv.tick, "sim_time": sim_clock(mv.tick), "running": mv.running, "auto": mv.auto,
            "auto_approve": mv.auto_approve, "scenario": bool(mv.scenario), "universes": out,
            "relief": mv.relief[:20], "transfers": list(mv.transfers.values())[:30],
            "portals": mv.portals, "bigdata": mv.bigdata.stats(), "security": mv.gate.stats,
            "feed": mv.feed[-40:]}


def sim_hour(tick: int) -> float:
    m = 6 * 60 + tick * C.SIM_MINUTES_PER_TICK
    return round((m % 1440) / 60, 3)


def sim_clock(tick: int) -> str:
    m = 6 * 60 + tick * C.SIM_MINUTES_PER_TICK  # the crisis starts at 06:00
    return f"Day {m // 1440 + 1} {m % 1440 // 60:02d}:{m % 60:02d}"


def universe_state(mv, uid: str) -> dict:
    us = mv.universes[uid]
    roads = {rid: [r["status"], r["risk"]] for rid, r in us.roads.items() if r["status"] != "OPEN" or r["risk"] > 0}
    cells = {cid: [c["population"], c["status"], round(c["intensity"], 2), c["evacuated"]]
             for cid, c in us.cells.items()}
    facs = {}
    for fid, f in us.facilities.items():
        facs[fid] = {"phantom_beds": f.get("phantom_beds", 0), "status": f["operational_status"], "capacity": f["capacity"], "occupancy": f["current_occupancy"],
                     "damage": f["damage_level"], "refugees": f.get("refugees", 0),
                     "inventory": {r: [round(v["available"]), round(v["reserved"]), v["unit"]] for r, v in f["inventory"].items()}}
    incidents = []
    for inc in sorted(us.incidents.values(), key=lambda i: -i["tick"]):
        incidents.append({k: inc[k] for k in ("event_id", "event_type", "severity", "radius_km", "lat", "lon", "status",
                                              "tick", "exposed", "vulnerable", "districts", "casualties_est",
                                              "roads_hit", "reference")}
                         | {"p": L(inc["x"], inc["y"]), "trapped": inc.get("trapped", 0), "rescued": inc.get("rescued", 0),
                            "fake": inc.get("fake", False), "villain": inc.get("villain", ""),
                            "facilities_hit": len(inc["facilities_hit"]), "roads_changed": len(inc["roads_changed"]),
                            "evidence": inc.get("evidence"), "reports": inc.get("reports", 1),
                            "district_names": [us.districts[d]["district_name"] for d in inc["districts"]]})
    evacs = [{"id": e["evac_id"], "kind": e["kind"], "origin": e["origin"], "dest": e["dest"], "people": e["people"],
              "vulnerable": e["vulnerable"], "status": e["status"], "remaining": e["remaining"], "eta_total": e["eta_total"],
              "travel_min": e["route"]["travel_min"], "rerouted": e.get("rerouted", 0), "line": _ll(us, e["route"]["nodes"]),
              "xy": _lx(us, e["route"]["nodes"])}
             for e in us.evacuations.values() if e["status"] != "COMPLETED"]
    ships = [{"id": s["ship_id"], "source": s["source"], "dest": s["dest"], "resource": s["resource"], "qty": s["qty"],
              "unit": s["unit"], "status": s["status"], "remaining": s["remaining"], "travel_min": s["route"]["travel_min"],
              "rerouted": s.get("rerouted", 0), "line": _ll(us, s["route"]["nodes"]), "xy": _lx(us, s["route"]["nodes"]),
              "eta_total": s["eta_total"]}
             for s in us.shipments.values() if s["status"] != "COMPLETED"]
    plan_ev = [{"kind": i["kind"], "origin": i["origin"], "dest": i["dest"], "people": i["people"],
                "vulnerable": i["vulnerable"], "priority": i["priority"], "rank": i["rank"], "reason": i["reason"],
                "travel_min": i["route"]["travel_min"], "max_risk": i["route"]["max_risk"],
                "line": _ll(us, i["route"]["nodes"]), "xy": _lx(us, i["route"]["nodes"]),
                "fastest": ({"travel_min": i["fastest"]["travel_min"], "max_risk": i["fastest"]["max_risk"],
                             "xy": _lx(us, i["fastest"]["nodes"]), "same": i["fastest"]["roads"] == i["route"]["roads"]}
                            if i.get("fastest") else None)}
               for i in us.plan["evacuation"]]
    plan_al = [{"source": i["source"], "dest": i["dest"], "resource": i["resource"], "qty": i["qty"], "unit": i["unit"],
                "reason": i["reason"], "travel_min": i["route"]["travel_min"]} for i in us.plan["allocation"]]
    heroes = []

    def hero_view(h, home, visiting=False, at=None):
        m = next((m for u in mv.universes.values() for m in u.hero_missions.values()
                  if m["hero_id"] == h["hero_id"] and m["status"] != "COMPLETED"), None)
        x, y = at if at else (h["x"], h["y"])
        tgt = None
        if m:
            inc = mv.universes[uid].incidents.get(m["incident"])
            if inc:
                tgt = L(inc["x"], inc["y"])
        return {"hero_id": h["hero_id"], "name": h["hero_name"], "capabilities": h["capabilities"],
                "availability": h["availability"], "assignment": h["active_assignment_id"], "home": home,
                "speed": h["max_speed_kmh"], "restrictions": h["operational_restrictions"], "visiting": visiting,
                "pos": _pt(x, y), "xy": L(x, y), "target": tgt, "missions": h["missions"],
                "mission": ({"id": m["mission_id"], "incident": m["incident"], "status": m["status"],
                             "remaining": m["remaining"]} if m else None),
                "rescued_total": h.get("rescued_total", 0), "log": h.get("log", [])[-12:][::-1]}

    for h in us.heroes.values():
        heroes.append(hero_view(h, uid))
    for m in us.hero_missions.values():  # heroes visiting through a portal
        if m["status"] != "COMPLETED" and m["hero_universe"] != uid:
            inc = us.incidents.get(m["incident"])
            hh = mv.universes[m["hero_universe"]].heroes[m["hero_id"]]
            heroes.append(hero_view(hh, m["hero_universe"], True, (inc["x"] + 80, inc["y"] + 80) if inc else None))
    missions = [{k: m[k] for k in ("mission_id", "hero_id", "hero_name", "hero_universe", "incident", "status", "remaining")}
                for m in us.hero_missions.values() if m["status"] != "COMPLETED"]
    hotspots = [dict(h, xy=L(*lonlat_to_xy(h["lon"], h["lat"]))) for h in mv.bigdata.hotspots.get(uid, [])]
    return {"tick": mv.tick, "sim_time": sim_clock(mv.tick), "hour": sim_hour(mv.tick), "universe": uid,
            "version": us.version, "defenses": mv.gate.defenses, "tick_seconds": getattr(mv, "tick_seconds", C.TICK_SECONDS),
            "phantom": {f"{fid}/{r}": round(v.get("phantom", 0)) for fid, f in us.facilities.items()
                        for r, v in f["inventory"].items() if v.get("phantom")},
            "stability": mv.stability(uid), "roads": roads, "cells": cells, "facilities": facs,
            "incidents": incidents, "evacuations": evacs, "shipments": ships,
            "plan": {"evacuation": plan_ev, "allocation": plan_al, "allocation_summary": us.plan["allocation_summary"],
                     "evac_summary": us.plan.get("evac_summary", {}), "heroes": mv.hero_recs[uid]},
            "heroes": heroes, "missions": missions, "hotspots": hotspots,
            "depletion": mv.bigdata.depletion(uid), "notifications": us.notifications[-30:],
            "districts": district_rollup(us), "zero_hour": zero_hour_view(mv, uid)}


def zero_hour_view(mv, uid: str) -> dict | None:
    """ZERO HOUR operation: triage board, fleet trips with signed orders, capacities, and the plan comparison."""
    op = mv.zero_hour.get(uid)
    if not op:
        return None
    from .ops.zerohour import priority
    us = mv.universes[uid]
    now = (mv.tick - op["t0"]) * C.SIM_MINUTES_PER_TICK
    clock = mv._zh_clock(op)
    name = lambda fid: us.facilities[fid]["facility_name"] if fid else None
    people = sorted(op["people"], key=lambda p: -priority(p))
    ppl = [{"id": p["id"], "age": p["age"], "triage": p["triage"], "condition": p["condition"],
            "severity": p["severity"], "prio": round(priority(p), 1), "dest": p.get("dest"), "dest_name": name(p.get("dest")),
            "vehicle": p.get("vehicle"), "trip": p.get("trip"), "pickup": p.get("pickup"), "arrive": p.get("arrive"),
            "eta": clock(p.get("arrive")) if p.get("arrive") is not None else None, "status": p["status"]}
           for p in people]
    trips = []
    for t in op["trips"]:
        if now < t["depart"]:
            st = "ORDER SENT" if now >= t["depart"] - 10 else "QUEUED"
        elif now < t["arrive"]:
            st = "EN ROUTE"
        elif t["back"] and now < t["back"]:
            st = "RETURNING"
        else:
            st = "DONE"
        trips.append({k: t[k] for k in ("trip_id", "vehicle", "type", "crew", "n", "depart", "arrive", "back", "dest",
                                        "people", "stops", "triage", "via", "order", "signature", "verified", "track")}
                     | {"dest_name": name(t["dest"]), "status": st, "depart_clock": clock(t["depart"]),
                        "arrive_clock": clock(t["arrive"])})
    used = sorted({p["dest"] for p in op["people"] if p.get("dest")} | {g["dest"] for g in op["stranded"] if g.get("dest")}
                  | ({op["nearest_hospital"]} if op["nearest_hospital"] else set()))
    facs = []
    alloc = {}
    for i in us.plan["allocation"]:
        if i["dest"] in used:
            alloc.setdefault(i["dest"], {}).setdefault(i["resource"], 0)
            alloc[i["dest"]][i["resource"]] += i["qty"]
    for fid in used:
        f = us.facilities[fid]
        zh_in = sum(1 for p in op["people"] if p.get("dest") == fid) + \
            sum(g["people"] for g in op["stranded"] if g.get("dest") == fid)
        arrived = sum(1 for p in op["people"] if p.get("dest") == fid and p["status"] == "ARRIVED") + \
            sum(g["people"] for g in op["stranded"] if g.get("dest") == fid and g.get("arrived"))
        occ = f["current_occupancy"] + us.zh_reserved.get(fid, 0)
        facs.append({"id": fid, "name": f["facility_name"], "type": f["facility_type"], "capacity": f["capacity"],
                     "occupancy": occ, "pct": round(occ / max(f["capacity"], 1), 3), "zero_hour_in": zh_in,
                     "arrived": arrived, "p": L(f["x"], f["y"]), "supplies": alloc.get(fid, {}),
                     "nearest": fid == op["nearest_hospital"]})
    s = op["stranded"]
    base = us.facilities[op["base"]] if op["base"] else None
    counts = {}
    for p in op["people"]:
        counts[p["triage"]] = counts.get(p["triage"], 0) + 1
    return {"status": op["status"], "now": now, "clock": clock(now), "start_clock": clock(0), "inputs": op["inputs"],
            "sanctuary": {"id": op["sanctuary"], "name": op["sanctuary_name"],
                          "p": L(us.facilities[op["sanctuary"]]["x"], us.facilities[op["sanctuary"]]["y"])},
            "event_id": op["event_id"], "zone": op["zone"], "ccp": L(*us.node_xy[op["ccp"]]),
            "base": {"name": base["facility_name"], "p": L(base["x"], base["y"])} if base else None,
            "people": ppl, "counts": counts, "stranded": [{k: g.get(k) for k in ("id", "people", "status", "p", "district",
                                                                               "vehicle", "dest", "on_the_way", "detour_min", "arrive", "arrived")}
                                                          | {"dest_name": name(g.get("dest"))} for g in s],
            "trips": trips, "facilities": facs, "compare": op["compare"], "revisions": op["revisions"],
            "log": [f for f in mv.feed if f["kind"] == "ZERO HOUR" and f["universe"] == uid][-12:],
            "tick_minutes": C.SIM_MINUTES_PER_TICK}


def district_rollup(us) -> list[dict]:
    out = []
    for did, d in us.districts.items():
        cells = [c for c in us.cells.values() if c["district_id"] == did]
        facs = [f for f in us.facilities.values() if f["district_id"] == did]
        out.append({"district_id": did, "name": d["district_name"],
                    "population": int(sum(c["population"] for c in cells)),
                    "vulnerable": int(sum(c["vulnerable_population"] for c in cells)),
                    "unsafe_cells": sum(c["status"] == "UNSAFE" for c in cells),
                    "caution_cells": sum(c["status"] == "CAUTION" for c in cells),
                    "evacuated": int(sum(c["evacuated"] for c in cells)),
                    "hospitals": sum(f["facility_type"] == "HOSPITAL" for f in facs),
                    "shelters": sum(f["facility_type"] == "SHELTER" for f in facs),
                    "warehouses": sum(f["facility_type"] == "WAREHOUSE" for f in facs),
                    "offline": sum(f["operational_status"] == "OFFLINE" for f in facs),
                    "roads_blocked": sum(1 for r in us.roads.values() if r["district_id"] == did and r["status"] == "BLOCKED")})
    return out


def security_view(mv) -> dict:
    return {"stats": mv.gate.stats, "events": mv.gate.security_events[-80:][::-1],
            "quarantine": [{"id": k, "kind": q["kind"], "since": q["since"], "source": q["env"]["source_id"],
                            "payload": q["env"]["payload"]} for k, q in mv.gate.quarantine.items()],
            "ledger": mv.ledger.verify(), "audit_tail": mv.ledger.tail(25)[::-1],
            "suspended": {s: t for s, t in mv.gate.registry.suspended.items() if t >= mv.tick},
            "sources": sorted(mv.gate.registry.sources)}
