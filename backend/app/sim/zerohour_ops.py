"""Engine side of ZERO HOUR: start the crisis, run it tick by tick in parallel, re-plan if conditions change."""
from __future__ import annotations

import copy
import math
import random

from .. import config as C
from ..geo import xy_to_lonlat
from ..gis.spatial import intensity_at
from ..ops import zerohour as Z
from ..ops.evacuation import free_beds, hazard_at, safe_shelters


class ZeroHourMixin:
    zero_hour: dict

    # ------------------------------------------------------------- helpers
    def _zh_clock(self, op):
        def clock(m):
            if m is None:
                return "-"
            t = 6 * 60 + op["t0"] * C.SIM_MINUTES_PER_TICK + m
            return f"{int(t) % 1440 // 60:02d}:{int(t) % 60:02d}"
        return clock

    def _zh_ccp(self, us, inc):
        """Casualty collection point: the nearest road junction outside the collapse with an open road."""
        best = None
        for n, (x, y) in us.node_xy.items():
            d = math.hypot(x - inc["x"], y - inc["y"])
            if d < inc["radius_km"] * 1000 * 0.9:
                continue
            if not any(us.roads[us.graph[n][m]["road_id"]]["status"] == "OPEN" for m in us.graph.neighbors(n)):
                continue
            if best is None or d < best[0]:
                best = (d, n)
        return best[1] if best else us.facilities[inc["sanctuary"]]["node_id"]

    def _zh_release(self, us, op, ids=None):
        for p in op["people"]:
            if p.get("dest") and p["status"] in ("WAITING",) and (ids is None or p["id"] in ids):
                us.zh_reserved[p["dest"]] = max(us.zh_reserved.get(p["dest"], 0) - 1, 0)
        for g in op["stranded"]:
            if g["status"] == "PICKED_UP" and g.get("dest") and (ids is None or g["id"] in ids):
                us.zh_reserved[g["dest"]] = max(us.zh_reserved.get(g["dest"], 0) - g["people"], 0)

    def _zh_reserve(self, us, op):
        for p in op["people"]:
            if p.get("dest") and p["status"] == "WAITING":
                us.zh_reserved[p["dest"]] = us.zh_reserved.get(p["dest"], 0) + 1
                us.zh_priority.add(p["dest"])
        for g in op["stranded"]:
            if g["status"] == "PICKED_UP" and not g.get("arrived"):
                us.zh_reserved[g["dest"]] = us.zh_reserved.get(g["dest"], 0) + g["people"]
                us.zh_priority.add(g["dest"])

    def _zh_orders(self, us, op, trips):
        by_p = {p["id"]: p for p in op["people"]}
        by_s = {g["id"]: g for g in op["stranded"]}
        clock = self._zh_clock(op)
        for t in trips:
            t["order"] = Z.order_text(us, t, by_p, by_s, clock)
            sig = Z.sign_order(t, t["order"], us.id)
            t.update(sig)
            self.ledger.append(kind="ZERO_HOUR_DISPATCH", universe=us.id, trip=t["trip_id"], vehicle=t["vehicle"],
                               signature=sig["signature"])

    # --------------------------------------------------------------- start
    def start_zero_hour(self, uid: str, facility_id: str | None = None, inputs: dict | None = None) -> dict:
        us = self.universes[uid]
        inp = {**Z.DEFAULTS, **{k: v for k, v in (inputs or {}).items() if v is not None}}
        inp["people"] = int(min(max(inp["people"], 1), 2000))
        inp["healthy"] = int(min(max(inp["healthy"], 0), inp["people"]))
        for k, lo, hi in (("cars", 0, 30), ("car_seats", 2, 9), ("ambulances", 0, 30), ("stretchers", 1, 4),
                          ("nearest_hospital_beds", 0, 500)):
            inp[k] = int(min(max(int(inp[k]), lo), hi))
        if inp["cars"] + inp["ambulances"] == 0:
            return {"ok": False, "error": "Zero Hour needs at least one vehicle"}
        old = self.zero_hour.get(uid)
        if old and old["status"] == "ACTIVE":
            return {"ok": False, "error": f"Zero Hour already running at {old['sanctuary_name']}. Stand it down first."}
        fid = facility_id or Z.pick_sanctuary(us)
        if not fid or fid not in us.facilities or us.facilities[fid]["facility_type"] != "SHELTER":
            return {"ok": False, "error": "pick a shelter (sanctuary) to collapse"}
        f = us.facilities[fid]
        if f["operational_status"] == "OFFLINE":
            return {"ok": False, "error": f"{f['facility_name']} is already offline"}
        R0 = Z.Routes(us)
        before = Z.plan_metrics(us)
        orig_evac = [{"dest": i["dest"], "people": i["people"], "roads": list(i["route"]["roads"]), "kind": i["kind"]}
                     for i in us.plan["evacuation"]]
        orig_alloc = [{"dest": i["dest"], "resource": i["resource"], "qty": i["qty"], "unit": i["unit"],
                       "roads": list(i["route"]["roads"])} for i in us.plan["allocation"]]
        lost = {r: round(v["available"]) for r, v in f["inventory"].items() if v["available"] > 0}

        # 1. the sanctuary collapses: a real, signed, sensor-confirmed incident
        lon, lat = xy_to_lonlat(f["x"], f["y"])
        res = self.trigger_incident(uid, "INFRASTRUCTURE_COLLAPSE", lon, lat, 0.95, 0.3, villain="ZERO HOUR")
        inc = us.incidents.get(res["event_id"])
        if inc is None:
            return {"ok": False, "error": f"collapse report not accepted: {res.get('reason')}"}
        f["operational_status"], f["capacity"], f["current_occupancy"] = "OFFLINE", 0, 0
        f["collapsed"] = True
        for v in f["inventory"].values():
            v["available"], v["reserved"] = 0.0, 0.0
        inc["sanctuary"] = fid
        inc["casualties_pending"] = 0  # Zero Hour handles this site's casualties itself
        self.reroute(us)

        # 2. crisis inputs: the nearest hospital is already busy
        R = Z.Routes(us)
        ccp = self._zh_ccp(us, inc)
        hosp = Z.nearest(us, ccp, ("HOSPITAL",), R)
        if hosp:
            h = us.facilities[hosp]
            incoming = h["capacity"] - h["current_occupancy"] - free_beds(us).get(hosp, 0)
            h["current_occupancy"] = max(h["capacity"] - incoming - inp["nearest_hospital_beds"], 0)
        base = Z.nearest(us, ccp, ("EMERGENCY_STATION",), R) or Z.nearest(us, ccp, ("WAREHOUSE",), R)
        base_node = us.facilities[base]["node_id"] if base else ccp
        beds, rooms = free_beds(us), safe_shelters(us)
        roster = Z.make_roster(inp["people"], inp["healthy"], seed=sum(map(ord, fid + uid)) + self.tick)
        rng = random.Random(self.tick + 7)
        # stranded people wait along the corridor toward the nearest shelters (cars meet them on the way)
        corridor = sorted((R.tt(ccp, us.facilities[s]["node_id"]), s) for s in rooms)
        corridor = [s for t, s in corridor if t < math.inf and R.get(ccp, us.facilities[s]["node_id"])
                    and len(R.get(ccp, us.facilities[s]["node_id"])["nodes"]) >= 6]
        stranded = Z.stranded_groups(us, ccp, us.facilities[corridor[0]]["node_id"], R, rng) \
            if (inp["stranded"] and corridor) else []

        # baselines on copies: first-come-first-served, and "everyone to the nearest hospital"
        fifo_people, fifo_str = copy.deepcopy(roster), copy.deepcopy(stranded)
        fifo_trips = Z.run_plan(us, ccp, base_node, fifo_people, fifo_str, dict(beds), dict(rooms), inp, R, "FIFO")
        injured = inp["people"] - inp["healthy"]
        nb = beds.get(hosp, 0) if hosp else 0

        op = {"t0": self.tick, "status": "ACTIVE", "inputs": inp, "sanctuary": fid, "sanctuary_name": f["facility_name"],
              "event_id": inc["event_id"], "ccp": ccp, "base": base, "base_node": base_node,
              "zone": {"p": [round(inc["x"] - C.ANCHOR_E, 1), round(inc["y"] - C.ANCHOR_N, 1)],
                       "r": inc["radius_km"] * 1000},
              "people": roster, "stranded": stranded, "trips": [], "revisions": 0, "log": [],
              "nearest_hospital": hosp, "lost_stock": lost, "before": before}
        trips = Z.run_plan(us, ccp, base_node, roster, stranded, beds, rooms, inp, R, "TRIAGE")
        op["trips"] = trips
        self._zh_reserve(us, op)
        self._zh_orders(us, op, trips)
        self.zero_hour[uid] = op

        # 3. the normal plan is recomputed around the new constraints
        self.replan(uid)
        after = Z.plan_metrics(us)
        blocked = {r for r, v in us.roads.items() if v["status"] == "BLOCKED"}
        op["compare"] = {
            "before": before, "after": after,
            "original_under_new": {
                "people_sent_to_collapsed": int(sum(e["people"] for e in orig_evac if e["dest"] == fid)),
                "routes_now_blocked": int(sum(1 for e in orig_evac + orig_alloc if set(e["roads"]) & blocked)),
                "supplies_to_collapsed": {a["resource"]: a["qty"] for a in orig_alloc if a["dest"] == fid},
                "lost_stock": lost,
            },
            "revised": {"people_sent_to_collapsed": int(sum(i["people"] for i in us.plan["evacuation"] if i["dest"] == fid)),
                        "routes_now_blocked": int(sum(1 for i in us.plan["evacuation"] + us.plan["allocation"]
                                                      if set(i["route"]["roads"]) & blocked))},
            "triage_vs_fifo": {"triage": Z.outcome(roster, trips), "fifo": Z.outcome(fifo_people, fifo_trips)},
            "nearest_hospital_only": {"hospital": us.facilities[hosp]["facility_name"] if hosp else None,
                                      "beds": nb, "injured": injured, "over_capacity": max(injured - nb, 0)},
        }
        o = op["compare"]["triage_vs_fifo"]["triage"]
        self.log("ZERO HOUR", f"PRIMARY SANCTUARY LOST: {f['facility_name']} collapsed. {inp['people']} displaced "
                              f"({inp['healthy']} healthy, {injured} injured). Safe capacity "
                              f"{before['safe_capacity']:,} -> {after['safe_capacity']:,}.", uid)
        self.log("ZERO HOUR", f"Triage plan: {len(trips)} signed vehicle trips, critical patients at hospital by "
                              f"{o['red_worst_min']} min, {o['unmet']} people with unmet need.", uid)
        return {"ok": True, "sanctuary": f["facility_name"], "event_id": inc["event_id"], "trips": len(trips)}

    def stop_zero_hour(self, uid: str):
        op = self.zero_hour.pop(uid, None)
        us = self.universes[uid]
        if op:
            self._zh_release(us, op)
        us.zh_reserved, us.zh_priority = {}, set()
        self.replan(uid)

    # ---------------------------------------------------------------- tick
    def _zh_now(self, op):
        return (self.tick - op["t0"]) * C.SIM_MINUTES_PER_TICK

    def _zh_progress(self, us):
        op = self.zero_hour.get(us.id)
        if not op or op["status"] != "ACTIVE":
            return
        now = self._zh_now(op)
        delivered = 0
        for p in op["people"]:
            if p["status"] == "WAITING" and p.get("pickup") is not None and p["pickup"] <= now:
                p["status"] = "IN_TRANSIT"
            if p["status"] == "IN_TRANSIT" and p["arrive"] <= now:
                f = us.facilities[p["dest"]]
                f["current_occupancy"] += 1
                if p["triage"] != "GREEN":
                    f["patients_in"] = f.get("patients_in", 0) + 1
                us.zh_reserved[p["dest"]] = max(us.zh_reserved.get(p["dest"], 0) - 1, 0)
                p["status"] = "ARRIVED"
                delivered += 1
        for g in op["stranded"]:
            if g["status"] == "PICKED_UP" and not g.get("arrived") and g.get("arrive") is not None and g["arrive"] <= now:
                us.facilities[g["dest"]]["current_occupancy"] += g["people"]
                us.zh_reserved[g["dest"]] = max(us.zh_reserved.get(g["dest"], 0) - g["people"], 0)
                g["arrived"] = True
                delivered += g["people"]
        if delivered:
            us.bump()
        left = [p for p in op["people"] if p["status"] in ("WAITING", "IN_TRANSIT")]
        if not left and all(g["status"] != "PICKED_UP" or g.get("arrived") for g in op["stranded"]):
            op["status"] = "COMPLETE"
            unmet = sum(1 for p in op["people"] if p["status"].startswith("UNMET"))
            self.log("ZERO HOUR", f"Zero Hour complete at T+{now} min: everyone reachable is in a bed or shelter; "
                                  f"{unmet} with unmet need reported.", us.id)

    def _zh_on_change(self, us):
        """Conditions changed during Zero Hour: re-plan everyone who has not left yet."""
        op = self.zero_hour.get(us.id)
        if not op or op["status"] != "ACTIVE":
            return
        now = self._zh_now(op)
        blocked = {r for r, v in us.roads.items() if v["status"] == "BLOCKED"}

        def bad_dest(fid):
            f = us.facilities[fid]
            lim = 0.05 if f["facility_type"] == "SHELTER" else 0.3
            return f["operational_status"] == "OFFLINE" or hazard_at(us, f["geom"]) > lim

        future = [t for t in op["trips"] if t["depart"] > now]
        broken = [t for t in future if bad_dest(t["dest"])]
        R = Z.Routes(us)
        for t in future:
            if t in broken:
                continue
            # roads: does the planned drive still exist?
            pts = t["track"]
            if any(us.roads[r]["status"] == "BLOCKED" for r in self._zh_roads(us, t)):
                broken.append(t)
        if not broken:
            return
        # release and reset everything not yet departed
        keep = [t for t in op["trips"] if t["depart"] <= now]
        drop_ids = {t["trip_id"] for t in op["trips"] if t["depart"] > now}
        for p in op["people"]:
            if p.get("trip") in drop_ids or (p["status"] == "WAITING" and not p.get("trip")):
                if p.get("dest"):
                    us.zh_reserved[p["dest"]] = max(us.zh_reserved.get(p["dest"], 0) - 1, 0)
                p.update(status="NEW", dest=None, trip=None, vehicle=None, pickup=None, arrive=None)
        for g in op["stranded"]:
            if g.get("trip") in drop_ids:
                us.zh_reserved[g["dest"]] = max(us.zh_reserved.get(g["dest"], 0) - g["people"], 0)
                g.update(status="STRANDED", dest=None, trip=None, vehicle=None, arrive=None)
        ready, counts = {}, {}
        for t in keep:
            counts[t["vehicle"]] = max(counts.get(t["vehicle"], 0), t["n"])
            ready[t["vehicle"]] = max(ready.get(t["vehicle"], now), t["back"] or t["arrive"])
        for v in Z.make_fleet(op["inputs"]):
            ready.setdefault(v["id"], max(now, Z.MOBILISE_MIN[v["type"]] + R.tt(op["base_node"], op["ccp"])))
        beds, rooms = free_beds(us), safe_shelters(us)
        new = Z.run_plan(us, op["ccp"], op["base_node"], op["people"], op["stranded"], beds, rooms, op["inputs"], R,
                         "TRIAGE", ready=ready, trip_counts=counts)
        self._zh_orders(us, op, new)
        op["trips"] = keep + new
        self._zh_reserve_new(us, op, new)
        op["revisions"] += 1
        moved = sum(len(t["people"]) for t in new)
        self.log("ZERO HOUR", f"Conditions changed: Zero Hour re-planned {len(broken)} broken trips; "
                              f"{moved} people get new routes/destinations (revision {op['revisions']}).", us.id)
        self.replan(us.id)

    def _zh_reserve_new(self, us, op, new):
        ids = {t["trip_id"] for t in new}
        for p in op["people"]:
            if p.get("trip") in ids or (p["status"] == "WAITING" and p.get("dest") and not p.get("trip")):
                us.zh_reserved[p["dest"]] = us.zh_reserved.get(p["dest"], 0) + 1
                us.zh_priority.add(p["dest"])
        for g in op["stranded"]:
            if g.get("trip") in ids:
                us.zh_reserved[g["dest"]] = us.zh_reserved.get(g["dest"], 0) + g["people"]

    def _zh_roads(self, us, t):
        if "roads" not in t:
            roads, prev = [], None
            nodes_xy = {(round(x - C.ANCHOR_E, 1), round(y - C.ANCHOR_N, 1)): n for n, (x, y) in us.node_xy.items()}
            for _, x, y in t["track"]:
                n = nodes_xy.get((x, y))
                if n and prev and n != prev and us.graph.has_edge(prev, n):
                    roads.append(us.graph[prev][n]["road_id"])
                prev = n or prev
            t["roads"] = roads
        return t["roads"]
