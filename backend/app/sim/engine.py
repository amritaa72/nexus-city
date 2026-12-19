"""The S.H.I.E.L.D. Helicarrier core: one Multiverse object owns ALL state.

Loop per accepted event:  DETECT -> VALIDATE -> ASSESS -> DEMAND -> ALLOCATE
-> ROUTE -> RESPOND (Fury approves) -> ADAPT. Nothing is regenerated per
event; incidents mutate roads, facilities and cells, then only plans are
recomputed and committed movements are rerouted if their roads broke.

Physical truth vs reports: a genuine incident first creates GROUND TRUTH
(which drives the sensors), then a signed report goes through the security
gate. A fabricated report has no ground truth, so the sensors never
corroborate it and it is quarantined then rejected.
"""
from __future__ import annotations

import csv
import math
import random

from .. import config as C
from ..analytics.bigdata import BigData, TICKS_PER_DAY
from ..geo import lonlat_to_xy, xy_to_lonlat
from ..gis.spatial import apply_damage, assess, refresh_hazard
from ..ops import heroes as hero_ops
from ..ops.allocation import plan_allocation, supply_points
from ..ops.evacuation import committed_out, eta_ticks, hazard_at, plan_evacuation, safe_shelters
from ..ops.multiverse import plan_relief
from ..routing.router import path_is_open, route
from ..security.crypto import envelope
from ..security.gate import Gate
from ..security.ledger import Ledger
from ..world.generator import generate_all
from ..world.state import UniverseState

CONSUMED = ("WATER", "FOOD", "MEDICAL_KITS", "MEDICINES")


from .zerohour_ops import ZeroHourMixin


class Multiverse(ZeroHourMixin):
    def __init__(self, data_dir=C.GENERATED_DIR, history_dir=C.HISTORY_DIR):
        self.data_dir, self.history_dir = data_dir, history_dir
        if not (data_dir / "data_manifest.json").exists():
            generate_all(data_dir)
        self.reset()

    # ------------------------------------------------------------------ setup
    def reset(self):
        self.universes = {u["id"]: UniverseState(u, self.data_dir) for u in C.UNIVERSES}
        for us in self.universes.values():
            us.node_ll = {}
            for nid, (x, y) in us.node_xy.items():
                lon, lat = xy_to_lonlat(x, y)
                us.node_ll[nid] = [round(lat, 6), round(lon, 6)]
        self.portals = []
        with open(self.data_dir / "portals.csv") as fh:
            for row in csv.DictReader(fh):
                row["capacity_per_transfer"] = float(row["capacity_per_transfer"])
                row["travel_time_min"] = float(row["travel_time_min"])
                self.portals.append(row)
        self.tick = 0
        self.running = True
        self.auto = False
        self.auto_approve = False
        self.rng = random.Random(C.RANDOM_SEED)
        self.ledger = Ledger()
        self.gate = Gate(self)
        if hasattr(self, "bigdata"):
            self.bigdata.con.close()
        self.bigdata = BigData(self, self.history_dir)
        self.feed: list[dict] = []
        self.relief: list[dict] = []
        self.transfers: dict[str, dict] = {}
        self.hero_recs = {uid: [] for uid in self.universes}
        self.scenario: dict | None = None
        self.zero_hour: dict[str, dict] = {}
        self._n = {"evt": 0, "evac": 0, "ship": 0, "mis": 0, "xfer": 0}
        self.last_accepted_env = None
        for uid in self.universes:
            self.bigdata.ingest_tick(uid, 0)
            self.replan(uid)
        self.log("SYSTEM", "S.H.I.E.L.D. multiverse command online. Director Fury has the conn.")

    def _id(self, kind: str, prefix: str) -> str:
        self._n[kind] += 1
        return f"{prefix}-{self._n[kind]:04d}"

    def log(self, kind: str, text: str, uid: str = ""):
        self.feed.append({"tick": self.tick, "kind": kind, "universe": uid, "text": text})
        del self.feed[:-150]
        if uid:
            self.universes[uid].notify(self.tick, kind, text)

    # -------------------------------------------------------------- incidents
    def trigger_incident(self, uid: str, etype: str, lon: float | None = None, lat: float | None = None,
                         severity: float | None = None, radius_km: float | None = None, target_road: str | None = None,
                         source: str | None = None, genuine: bool = True, villain: str = "") -> dict:
        us = self.universes[uid]
        r0, s0, _ = C.EVENT_TYPES[etype]
        severity = float(severity if severity is not None else s0)
        radius_km = float(radius_km if radius_km is not None else r0)
        if lon is None or lat is None:
            x, y = self.random_land_point(us)
            lon, lat = xy_to_lonlat(x, y)
        x, y = lonlat_to_xy(lon, lat)
        eid = self._id("evt", "EVT")
        if genuine:  # the physical world changes first; sensors see it now
            us.ground_truth.append({"event_id": eid, "event_type": etype, "x": x, "y": y, "severity": severity,
                                    "radius_km": radius_km, "active": True})
            self.bigdata.ingest_tick(uid, self.tick)
        payload = {"event_id": eid, "universe_id": uid, "event_type": etype, "severity": round(severity, 3),
                   "latitude": lat, "longitude": lon, "radius_km": radius_km, "target_road": target_road or "",
                   "timestamp_tick": self.tick, "villain": villain}
        source = source or f"SENSOR-GW-{uid}"
        if self.gate.registry.suspended.get(source, -1) >= self.tick:
            self.log("SECURITY", f"{source} is suspended; report rerouted over the S.H.I.E.L.D. Field Ops channel", uid)
            source = "SHIELD-FIELD-OPS"
        env = envelope(source, "INCIDENT", payload)
        res = self.gate.submit(env)
        if res["outcome"] == "ACCEPTED":
            self.last_accepted_env = env
            self._accept(us, payload, res["x"], res["y"], res.get("evidence"))
        else:
            self.log("SECURITY", f"{eid} {etype} report {res['outcome']}: {res['reason']}", uid)
        return {"event_id": eid, **{k: v for k, v in res.items() if k not in ("x", "y")}}

    def _accept(self, us, p: dict, x: float, y: float, evidence: dict | None, fake: bool = False):
        inc = {"event_id": p["event_id"], "event_type": p["event_type"], "severity": p["severity"],
               "radius_km": p["radius_km"], "x": x, "y": y, "lat": p["latitude"], "lon": p["longitude"],
               "status": "ACTIVE", "tick": self.tick, "evidence": evidence, "target_road": p.get("target_road") or None,
               "reference": C.EVENT_TYPES[p["event_type"]][2]}
        impact = assess(us, inc)
        changes = apply_damage(us, inc, impact)
        inc.update(exposed=impact["exposed"], vulnerable=impact["vulnerable"], districts=impact["districts"],
                   impact_cells=impact["cells"], facilities_hit=impact["facilities"], roads_hit=len(impact["roads"]),
                   casualties_est=impact["casualties_est"], casualties_pending=impact["casualties_est"],
                   roads_changed=changes["roads"], facilities_changed=changes["facilities"], fake=fake,
                   villain=p.get("villain", ""), trapped=0, rescued=0)
        # some people are trapped under debris or behind the breach: only rescue-capable heroes reach them
        want = int(impact["exposed"] * C.TRAPPED_RATE * inc["severity"])
        for cid in sorted(impact["cells"], key=lambda k: -us.cells[k]["population"]):
            if want <= 0:
                break
            n = min(want, us.cells[cid]["population"] // 10)
            us.cells[cid]["population"] -= n
            inc["trapped"] += n
            want -= n
        us.incidents[inc["event_id"]] = inc
        refresh_hazard(us)
        names = ", ".join(us.districts[d]["district_name"] for d in impact["districts"]) or "open ground"
        if fake:
            self.log("CYBER", f"DECEPTION WORKED: fake {inc['event_type']} in {names} accepted as real", us.id)
        self.log("INCIDENT", f"{inc['event_id']} {inc['event_type']} in {names}: {inc['exposed']:,} exposed "
                             f"({inc['vulnerable']:,} vulnerable), {len(changes['roads'])} roads and "
                             f"{len(changes['facilities'])} facilities hit, {inc['trapped']:,} trapped", us.id)
        self.reroute(us)
        self.replan(us.id)
        self._zh_on_change(us)

    def random_land_point(self, us):
        b = us.boundary.bounds
        while True:
            x, y = self.rng.uniform(b[0] + 300, b[2] - 300), self.rng.uniform(b[1] + 300, b[3] - 300)
            if not us.river.buffer(150).contains(_pt(x, y)):
                return x, y

    # ---------------------------------------------------------------- planning
    def replan(self, uid: str):
        us = self.universes[uid]
        ev = plan_evacuation(us)
        al = plan_allocation(us)
        us.plan = {"evacuation": ev["items"], "allocation": al["items"], "allocation_summary": al["summary"],
                   "evac_summary": {k: v for k, v in ev.items() if k != "items"}}
        self.hero_recs[uid] = hero_ops.recommend(self, us)
        self.relief = plan_relief(self)
        us.bump()

    def approve(self, uid: str | None, what: str, approver: str = "DIRECTOR") -> dict:
        done = {"evacuation": 0, "allocation": 0, "heroes": 0, "relief": 0}
        targets = [uid] if uid else list(self.universes)
        for u in targets:
            us = self.universes[u]
            if what in ("evacuation", "all"):
                for it in us.plan["evacuation"]:
                    eid = self._id("evac", "EVAC")
                    if it["kind"] == "MEDEVAC":
                        inc = us.incidents.get(it["incident"])
                        if inc:
                            inc["casualties_pending"] -= it["people"]
                    t = eta_ticks(it)
                    us.evacuations[eid] = {**it, "evac_id": eid, "status": "IN_PROGRESS", "eta_total": t,
                                           "remaining": t, "approved_by": approver, "tick": self.tick}
                    done["evacuation"] += 1
                    if it["origin"]:
                        us.cells[it["origin"]]["evacuation_status"] = "EVACUATING"
            if what in ("allocation", "all"):
                for it in us.plan["allocation"]:
                    inv = us.facilities[it["source"]]["inventory"][it["resource"]]
                    if inv["available"] - inv["reserved"] < it["qty"]:
                        continue  # never ship stock that is not there
                    inv["reserved"] += it["qty"]
                    sid = self._id("ship", "SHIP")
                    t = max(1, math.ceil(it["route"]["travel_min"] / C.SIM_MINUTES_PER_TICK))
                    us.shipments[sid] = {**it, "ship_id": sid, "status": "IN_TRANSIT", "eta_total": t, "remaining": t,
                                         "approved_by": approver, "tick": self.tick}
                    done["allocation"] += 1
            if what in ("heroes", "all"):
                for rec in list(self.hero_recs[u]):
                    if self.dispatch_hero(u, rec["hero_id"], rec["incident"], rec["hero_universe"]):
                        done["heroes"] += 1
            if done["evacuation"] or done["allocation"]:
                self.replan(u)
        if what in ("relief", "all") and uid is None or what == "relief":
            for rec in list(self.relief):
                if self.execute_relief(rec):
                    done["relief"] += 1
            self.relief = plan_relief(self)
        if any(done.values()):
            self.log("COMMAND", f"Director Fury approved: {done['evacuation']} evacuation moves, "
                                f"{done['allocation']} supply runs, {done['heroes']} hero dispatches, "
                                f"{done['relief']} portal relief transfers", uid or "")
        return done

    def reroute(self, us):
        """Re-plan only the committed movements whose roads or destinations broke."""
        for coll, origin_key in ((us.evacuations, "origin"), (us.shipments, "source")):
            for mid, m in coll.items():
                if m["status"] in ("COMPLETED", "CANCELLED", "STALLED"):
                    continue
                dest = us.facilities[m["dest"]]
                if dest["operational_status"] == "OFFLINE" or (coll is us.evacuations and hazard_at(us, dest["geom"]) > 0.3):
                    m["status"] = "CANCELLED"
                    if coll is us.shipments:
                        us.facilities[m["source"]]["inventory"][m["resource"]]["reserved"] -= m["qty"]
                    self.log("REROUTE", f"{mid} cancelled: destination {dest['facility_name']} is no longer safe; "
                                        f"re-planning", us.id)
                    continue
                if path_is_open(us, m["route"]["roads"]):
                    continue
                if m[origin_key] is None:
                    continue
                start = us.cells[m["origin"]]["node_id"] if coll is us.evacuations else us.facilities[m["source"]]["node_id"]
                new = route(us, start, dest["node_id"])
                old_t = m["route"]["travel_min"]
                if new is None:
                    m["status"] = "STALLED"
                    self.log("REROUTE", f"{mid}: NO SAFE ROUTE to {dest['facility_name']} - held in place", us.id)
                    continue
                frac = m["remaining"] / max(m["eta_total"], 1)
                m["route"] = new
                m["eta_total"] = max(1, math.ceil(new["travel_min"] / C.SIM_MINUTES_PER_TICK))
                m["remaining"] = max(1, math.ceil(m["eta_total"] * max(frac, 0.5)))
                m["rerouted"] = m.get("rerouted", 0) + 1
                self.log("REROUTE", f"{mid} rerouted around blocked road: {old_t:.1f} -> {new['travel_min']:.1f} min",
                         us.id)
            for mid in [k for k, v in coll.items() if v["status"] == "CANCELLED"]:
                del coll[mid]
        # stalled movements retry every time the network changes
        for coll in (us.evacuations, us.shipments):
            for m in coll.values():
                if m["status"] == "STALLED":
                    start = us.cells[m["origin"]]["node_id"] if coll is us.evacuations else us.facilities[m["source"]]["node_id"]
                    new = route(us, start, us.facilities[m["dest"]]["node_id"])
                    if new:
                        m["route"], m["status"] = new, "IN_PROGRESS" if coll is us.evacuations else "IN_TRANSIT"

    # ------------------------------------------------------------------ heroes
    def dispatch_hero(self, uid, hero_id, incident_id, hero_uid=None) -> bool:
        us = self.universes[uid]
        home = self.universes[hero_uid or uid]
        h = home.heroes.get(hero_id)
        inc = us.incidents.get(incident_id)
        if not h or not inc or h["active_assignment_id"] or h["availability"] != "AVAILABLE":
            return False  # never double-assign
        mid = self._id("mis", "MIS")
        cross = home.id != us.id
        dist = 0.0 if cross else math.hypot(h["x"] - inc["x"], h["y"] - inc["y"]) / 1000
        travel = 1 if cross else max(1, math.ceil(dist / h["max_speed_kmh"] * 60 / C.SIM_MINUTES_PER_TICK))
        h["active_assignment_id"], h["availability"] = mid, "DEPLOYED"
        us.hero_missions[mid] = {"mission_id": mid, "hero_id": hero_id, "hero_universe": home.id,
                                 "hero_name": h["hero_name"], "incident": incident_id, "status": "EN_ROUTE",
                                 "remaining": travel, "travel": travel, "on_site": 8, "from": (h["x"], h["y"]), "tick": self.tick}
        self.log("AVENGERS", f"{h['hero_name']} dispatched to {incident_id} ({inc['event_type']})"
                             + (" through a Sling Ring portal" if cross else f", ETA {travel * 5} min"), uid)
        self.hero_recs[uid] = hero_ops.recommend(self, us)
        return True

    def _mission_effect(self, us, m):
        inc = us.incidents.get(m["incident"])
        home = self.universes[m["hero_universe"]]
        h = home.heroes[m["hero_id"]]
        caps = set(h["capabilities"])
        done = []
        if inc and inc["status"] == "ACTIVE":
            if caps & {"DIMENSIONAL", "COMBAT"}:
                inc["status"] = "CONTAINED"
                inc["contained_tick"] = self.tick
                for g in us.ground_truth:
                    if g["event_id"] == inc["event_id"]:
                        g["severity"] *= 0.4
                done.append("threat contained")
            if "HEAVY_RESCUE" in caps:
                n = 0
                for rid in inc["roads_changed"]:
                    if us.roads[rid]["status"] == "BLOCKED":
                        us.roads[rid]["status"] = "DAMAGED"
                        n += 1
                done.append(f"{n} blocked roads cleared")
            if "POWER_RESTORE" in caps:
                n = 0
                for fid in inc["facilities_changed"]:
                    f = us.facilities[fid]
                    if f["operational_status"] == "DEGRADED":
                        f["operational_status"], f["capacity"] = "OPERATIONAL", f["base_capacity"]
                        n += 1
                done.append(f"power restored to {n} facilities")
            if caps & {"URBAN_RESCUE", "HEAVY_RESCUE", "AERIAL"} and inc["trapped"] > 0:
                saved = inc["trapped"]
                inc["rescued"] += saved
                inc["trapped"] = 0
                h["rescued_total"] = h.get("rescued_total", 0) + saved
                self._house_rescued(us, saved)
                done.append(f"{saved:,} trapped civilians rescued")
            if caps & {"URBAN_RESCUE", "CROWD_CONTROL"}:
                n = 0
                for e in us.evacuations.values():
                    if e["status"] == "IN_PROGRESS" and e["origin"] in inc["impact_cells"] and e["remaining"] > 1:
                        e["remaining"] -= 1
                        n += 1
                done.append(f"{n} evacuation convoys sped up")
            refresh_hazard(us)
            self.reroute(us)
        h["active_assignment_id"] = ""
        h["missions"] += 1
        h.setdefault("log", []).append({"tick": self.tick, "mission": m["mission_id"], "incident": m["incident"],
                                        "universe": us.id, "event_type": inc["event_type"] if inc else "",
                                        "outcome": ", ".join(done) or "support given"})
        h["availability"] = "RECHARGING" if "Iron Man" in h["hero_name"] and h["missions"] >= 2 else "AVAILABLE"
        if h["availability"] == "RECHARGING":
            h["recharge_until"] = self.tick + 12
        if home.id == us.id and inc:
            h["x"], h["y"] = inc["x"] + 60, inc["y"] + 60
        self.log("AVENGERS", f"{h['hero_name']} completed {m['incident']}: {', '.join(done) or 'support given'}", us.id)

    def _house_rescued(self, us, n):
        for fid, room in sorted(safe_shelters(us).items(), key=lambda kv: -kv[1]):
            k = min(n, room)
            us.facilities[fid]["current_occupancy"] += k
            n -= k
            if n <= 0:
                return

    # ------------------------------------------------------------- attack mode
    def launch(self, uid: str, key: str, x: float | None = None, y: float | None = None, hero_id: str | None = None) -> dict:
        from . import attacks
        a = C.ARSENAL[key]
        if a["kind"] == "PHYSICAL":
            lon = lat = None
            if x is not None:
                lon, lat = xy_to_lonlat(x, y)
            self.log("VILLAIN", f"{a['villain']} strikes {uid}: {a['desc']}", uid)
            r = self.trigger_incident(uid, a["event_type"], lon, lat, source="SIM-ENGINE", villain=a["villain"])
            return {"attack": key, "villain": a["villain"], "kind": "PHYSICAL", **r}
        self.log("VILLAIN", f"{a['villain']} launches a cyber attack on {uid}: {a['desc']}", uid)
        r = attacks.run(self, a["drill"], uid, x, y, hero_id)
        return {"attack": key, "villain": a["villain"], "kind": "CYBER", **r}

    # ------------------------------------------------------------ portal relief
    def execute_relief(self, rec: dict) -> bool:
        src, dst = self.universes[rec["from"]], self.universes[rec["to"]]
        xid = self._id("xfer", "XFER")
        payload = {"transfer_id": xid, "portal_id": rec["portal_id"], "from": rec["from"], "to": rec["to"],
                   "resource": rec["resource"], "qty": rec["qty"]}
        res = self.gate.submit(envelope(f"PORTAL-{rec['from']}", "PORTAL_MANIFEST", payload))
        if res["outcome"] != "ACCEPTED":
            return False
        if rec["resource"] == "PEOPLE":
            left = rec["qty"]
            moving = committed_out(src)
            for c in sorted(src.cells.values(), key=lambda c: -c["intensity"]):
                if c["status"] != "UNSAFE" or left <= 0:
                    continue
                n = min(left, c["population"] - moving.get(c["grid_id"], 0))
                if n <= 0:
                    continue
                v = int(c["vulnerable_population"] * n / max(c["population"], 1))
                c["population"] -= n
                c["vulnerable_population"] -= v
                c["evacuated"] += n
                left -= n
            sent = rec["qty"] - left
            if sent <= 0:
                return False
            self.transfers[xid] = {**payload, "qty": int(sent), "status": "IN_PORTAL",
                                   "remaining": max(1, math.ceil(rec["eta_min"] / C.SIM_MINUTES_PER_TICK))}
            self.log("PORTAL", f"{xid}: {int(sent):,} civilians evacuated {rec['from']} -> {rec['to']} through "
                               f"{rec['portal_id']} (no shelter space left at home)", rec["from"])
            src.bump()
            return True
        left = rec["qty"]
        for f in sorted(supply_points(src).values(), key=lambda f: -f["inventory"].get(rec["resource"], {}).get("available", 0)):
            inv = f["inventory"].get(rec["resource"])
            if not inv or left <= 0:
                continue
            take = min(left, inv["available"] - inv["reserved"])
            if take > 0:
                inv["available"] -= take
                left -= take
        sent = rec["qty"] - left
        if sent <= 0:
            return False
        self.transfers[xid] = {**payload, "qty": int(sent), "remaining": max(1, math.ceil(rec["eta_min"] / C.SIM_MINUTES_PER_TICK)),
                               "status": "IN_PORTAL"}
        self.log("PORTAL", f"{xid}: {int(sent):,} {C.RESOURCE_UNITS[rec['resource']]} of {rec['resource']} "
                           f"{rec['from']} -> {rec['to']} via {rec['portal_id']}", rec["to"])
        return True

    # -------------------------------------------------------------------- tick
    def step(self):
        self.tick += 1
        for uid, us in self.universes.items():
            self._progress(us)
            self._zh_progress(us)
            self._consume(us)
            self._lifecycle(us)
            self.bigdata.ingest_tick(uid, self.tick)
            self.bigdata.detect_hotspots(uid)
            if self.auto and self.rng.random() < C.AUTO_EVENT_PROB:
                et = self.rng.choice(list(C.EVENT_TYPES))
                self.trigger_incident(uid, et, severity=self.rng.uniform(0.5, 0.95), source="SIM-ENGINE")
        for q, ev in self.gate.recheck_quarantine():
            p = q["env"]["payload"]
            self._accept(self.universes[p["universe_id"]], p, q["x"], q["y"], ev)
        for xid, t in list(self.transfers.items()):
            t["remaining"] -= 1
            if t["remaining"] <= 0:
                dst = self.universes[t["to"]]
                if t["resource"] == "PEOPLE":
                    left = t["qty"]
                    for fid, room in sorted(safe_shelters(dst).items(), key=lambda kv: -kv[1]):
                        n = min(left, room)
                        dst.facilities[fid]["current_occupancy"] += n
                        dst.facilities[fid]["refugees"] = dst.facilities[fid].get("refugees", 0) + n
                        left -= n
                        if left <= 0:
                            break
                    self.log("PORTAL", f"{xid}: {t['qty'] - left:,} refugees from {t['from']} sheltered in {t['to']}",
                             t["to"])
                    del self.transfers[xid]
                    continue
                depots = sorted(supply_points(dst).values(), key=lambda f: -f["capacity"])
                if depots:
                    inv = depots[0]["inventory"].setdefault(t["resource"], {"available": 0.0, "reserved": 0.0,
                                                                          "unit": C.RESOURCE_UNITS[t["resource"]]})
                    inv["available"] += t["qty"]
                    self.log("PORTAL", f"{xid} arrived in {t['to']} at {depots[0]['facility_name']}", t["to"])
                del self.transfers[xid]
        if self.tick % 2 == 0:
            for uid in self.universes:
                self.replan(uid)
        if self.auto_approve:
            self.approve(None, "all")
        if self.scenario:
            self._scenario_step()
        if self.tick % 50 == 0:
            self.bigdata.prune()

    def _progress(self, us):
        for e in us.evacuations.values():
            if e["status"] != "IN_PROGRESS":
                continue
            e["remaining"] -= 1
            if e["remaining"] <= 0:
                e["status"] = "COMPLETED"
                dest = us.facilities[e["dest"]]
                if e["origin"]:
                    c = us.cells[e["origin"]]
                    n = min(e["people"], c["population"])
                    v = min(e["vulnerable"], c["vulnerable_population"])
                    c["population"] -= n
                    c["vulnerable_population"] -= v
                    c["evacuated"] += n
                    if c["population"] <= 0:
                        c["evacuation_status"] = "EVACUATED"
                dest["current_occupancy"] += e["people"]
                dest["vulnerable_in"] = dest.get("vulnerable_in", 0) + e["vulnerable"]
                if dest.get("phantom_beds") and dest["current_occupancy"] > dest["base_capacity"]:
                    over = dest["current_occupancy"] - dest["base_capacity"]
                    self.log("CYBER", f"{dest['facility_name']}: {over} patients arrived to beds that don't exist "
                                      f"(HYDRA bed tampering)", us.id)
        for s in us.shipments.values():
            if s["status"] != "IN_TRANSIT":
                continue
            s["remaining"] -= 1
            if s["remaining"] <= 0:
                s["status"] = "COMPLETED"
                src = us.facilities[s["source"]]["inventory"][s["resource"]]
                real = src["available"] - src.get("phantom", 0)
                short = max(0, s["qty"] - max(real, 0))
                src["available"] = max(src["available"] - s["qty"], 0)
                src["reserved"] = max(src["reserved"] - s["qty"], 0)
                if short:
                    src["phantom"] = max(src.get("phantom", 0) - short, 0)
                    s["short"] = short
                    self.log("CYBER", f"{s['ship_id']} arrived {short:,.0f} {s['unit']} SHORT: the stock at "
                                      f"{us.facilities[s['source']]['facility_name']} never existed (HYDRA phantom stock)", us.id)
                dst = us.facilities[s["dest"]]["inventory"].setdefault(
                    s["resource"], {"available": 0.0, "reserved": 0.0, "unit": s["unit"]})
                dst["available"] += s["qty"] - short
        for m in us.hero_missions.values():
            if m["status"] == "COMPLETED":
                continue
            if m["status"] == "EN_ROUTE":
                m["remaining"] -= 1
                h = self.universes[m["hero_universe"]].heroes[m["hero_id"]]
                inc = us.incidents.get(m["incident"])
                if inc and m["hero_universe"] == us.id:
                    f = 1 - m["remaining"] / max(m["travel"], 1)
                    h["x"] = m["from"][0] + (inc["x"] + 60 - m["from"][0]) * f
                    h["y"] = m["from"][1] + (inc["y"] + 60 - m["from"][1]) * f
                    h["last_fix_tick"] = self.tick
                if m["remaining"] <= 0:
                    m["status"] = "ON_SITE"
            elif m["status"] == "ON_SITE":
                m["on_site"] -= 1
                if m["on_site"] <= 0:
                    m["status"] = "COMPLETED"
                    self._mission_effect(us, m)
        for h in us.heroes.values():
            if h["availability"] == "RECHARGING" and self.tick >= h.get("recharge_until", 0):
                h["availability"] = "AVAILABLE"
        # drop old completed records so the state stays small
        for coll in (us.evacuations, us.shipments):
            old = [k for k, v in coll.items() if v["status"] == "COMPLETED" and self.tick - v["tick"] > 40]
            for k in old:
                del coll[k]

    def _consume(self, us):
        per_tick = 1.0 / TICKS_PER_DAY
        for fid, f in us.facilities.items():
            if f["facility_type"] not in ("SHELTER", "HOSPITAL", "MEDICAL_CENTRE") or f["current_occupancy"] <= 0:
                continue
            rates = C.DEMAND_PER_PERSON_DAY if f["facility_type"] == "SHELTER" else C.DEMAND_PER_PATIENT_DAY
            for res in CONSUMED:
                need = f["current_occupancy"] * rates.get(res, 0) * per_tick
                inv = f["inventory"].get(res)
                if need <= 0 or inv is None:
                    continue
                used = min(need, max(inv["available"] - inv["reserved"], 0))
                inv["available"] -= used
                self.bigdata.record_burn(us.id, fid, res, need)

    def _lifecycle(self, us):
        changed = False
        for inc in us.incidents.values():
            age = self.tick - inc["tick"]
            if inc["status"] == "ACTIVE" and age >= 72:  # ground teams contain it in ~6 sim hours
                inc["status"], inc["contained_tick"], changed = "CONTAINED", self.tick, True
            if inc["status"] == "CONTAINED" and self.tick - inc.get("contained_tick", self.tick) >= 24:
                inc["status"], changed = "RESOLVED", True
                for g in us.ground_truth:
                    if g["event_id"] == inc["event_id"]:
                        g["active"] = False
                for rid in inc["roads_changed"]:
                    us.roads[rid]["status"] = "OPEN"  # Damage Control repairs
                if inc["trapped"]:
                    self._house_rescued(us, inc["trapped"])
                    inc["rescued"] += inc["trapped"]
                    self.log("INCIDENT", f"Damage Control dug out {inc['trapped']:,} trapped people after 8 hours "
                                         f"(no rescue hero was sent)", us.id)
                    inc["trapped"] = 0
                self.log("INCIDENT", f"{inc['event_id']} resolved; Damage Control reopened "
                                     f"{len(inc['roads_changed'])} roads", us.id)
        if changed:
            refresh_hazard(us)
            self.reroute(us)

    # --------------------------------------------------------------- analytics
    def stability(self, uid: str) -> dict:
        us = self.universes[uid]
        active = [i for i in us.incidents.values() if i["status"] in ("ACTIVE", "CONTAINED")]
        exposed = sum(c["population"] for c in us.cells.values() if c["status"] == "UNSAFE")
        pop = max(us.population, 1)
        lt = self.bigdata.latest.get(uid)
        anom = float((lt["score"] > 4).mean()) if lt is not None else 0.0
        cov = min((s["min_coverage"] for s in us.plan["allocation_summary"].values()), default=1.0)
        offline = sum(f["operational_status"] == "OFFLINE" for f in us.facilities.values()) / len(us.facilities)
        si = 100 - min(exposed / pop * 300, 40) - min(anom * 150, 25) - 20 * (1 - cov) - min(offline * 60, 15)
        si = max(round(si, 1), 0)
        status = "STABLE" if si >= 80 else "STRAINED" if si >= 60 else "CRITICAL" if si >= 40 else "COLLAPSING"
        return {"index": si, "status": status, "active_incidents": len(active), "people_in_unsafe_zones": int(exposed),
                "anomalous_sensor_share": round(anom, 3), "min_supply_coverage": cov,
                "offline_facility_share": round(offline, 3)}

    # ---------------------------------------------------------------- scenario
    def start_scenario(self):
        self.reset()
        self.auto_approve = True
        self.scenario = {"t0": self.tick, "done": set()}
        self.log("SCENARIO", "Operation Last Sanctuary started (deterministic replay, seed 42). "
                             "Director Fury auto-approves recommendations.")

    def _scenario_step(self):
        from . import attacks
        t = self.tick - self.scenario["t0"]
        done = self.scenario["done"]
        U = "EARTH-1610"
        us = self.universes[U]

        def once(k, fn):
            if t >= k and k not in done:
                done.add(k)
                fn()

        def breach():
            c = us.districts["D01"]["geom"].centroid
            lon, lat = xy_to_lonlat(c.x, c.y)
            self.log("SCENARIO", "Event 1: a dimensional breach tears open over Brooklyn Heights.")
            self.trigger_incident(U, "DIMENSIONAL_BREACH", lon, lat, 0.9, 0.6)

        def collapse():
            rid = self._pick_route_road(us)
            if not rid:
                self.log("SCENARIO", "Event 2 skipped: no active route road found")
                return
            mid = us.roads[rid]["geom"].interpolate(0.5, normalized=True)
            lon, lat = xy_to_lonlat(mid.x, mid.y)
            self.log("SCENARIO", f"Event 2: {us.roads[rid]['name'] or rid} collapses under an active evacuation route.")
            self.trigger_incident(U, "INFRASTRUCTURE_COLLAPSE", lon, lat, 0.9, 0.12, target_road=rid)

        def tamper():
            self.log("SCENARIO", "Event 3: HYDRA uses a stolen gateway key to inflate warehouse stock.")
            attacks.run(self, "hydra_inventory", U)

        def skrull():
            self.log("SCENARIO", "Event 3b: a Skrull infiltrator files a fake breach report in Greenhaven.")
            attacks.run(self, "skrull_stolen_key", U)

        def second():
            c = us.districts["D03"]["geom"].centroid
            lon, lat = xy_to_lonlat(c.x, c.y)
            self.log("SCENARIO", "Event 4: Chitauri-style invasion hits Ironworks; Earth-65 grid fails.")
            self.trigger_incident(U, "ALIEN_INVASION", lon, lat, 0.85, 0.7)
            self.trigger_incident("EARTH-65", "ENERGY_DISRUPTION", severity=0.8, radius_km=0.9)
            self.trigger_incident("EARTH-65", "DIMENSIONAL_BREACH", severity=0.85, radius_km=0.6)

        def flood():
            self.log("SCENARIO", "Event 6: Ultron botnet floods the event gateway.")
            attacks.run(self, "ultron_flood", U)

        once(2, breach)
        once(7, collapse)
        once(10, tamper)
        once(12, skrull)
        once(16, second)
        once(24, flood)
        if t >= 30 and 30 not in done:
            done.add(30)
            self.log("SCENARIO", "Scenario complete. The city keeps running live.")
            self.scenario = None

    def _pick_route_road(self, us):
        best = None
        for e in us.evacuations.values():
            if e["status"] != "IN_PROGRESS":
                continue
            for rid in e["route"]["roads"]:
                r = us.roads[rid]
                if r["status"] != "OPEN" or r["risk"] > 0.4:
                    continue
                score = (r["road_type"] == "bridge") * 10 + e["people"] / 1000
                if best is None or score > best[0]:
                    best = (score, rid)
        return best[1] if best else None


def _pt(x, y):
    from shapely.geometry import Point
    return Point(x, y)
