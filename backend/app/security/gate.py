"""S.H.I.E.L.D. Cyber Division: the validation gate every external input passes.

Nothing reaches the world state without passing, in order:
  1 schema       2 rate limit (token bucket per source)   3 known, unrevoked source
  4 HMAC-SHA256 signature                                   5 clock skew window
  6 replay (nonce) and duplicate-ID protection              7 authorisation (source may send this kind/universe)
  8 semantic bounds (coordinates inside the city, value ranges)
  9 plausibility from the Big Data layer:
      incidents   -> must be corroborated by live sensor anomalies (a signed lie is still a lie)
      inventory   -> change must fit the historical delta distribution and physical capacity
      locations   -> implied speed must be physically possible for that responder
Failing 1-8 = REJECTED. Failing 9 = QUARANTINED (held, never applied).
Physical incidents and cyber security events are kept in separate logs.
"""
from __future__ import annotations

import time
from collections import deque

from .. import config as C
from ..geo import lonlat_to_xy
from .crypto import verify

KINDS = {
    "INCIDENT": {"event_id": str, "universe_id": str, "event_type": str, "severity": (int, float),
                 "latitude": (int, float), "longitude": (int, float), "radius_km": (int, float)},
    "INVENTORY": {"universe_id": str, "facility_id": str, "resource_type": str, "quantity_available": (int, float)},
    "CAPACITY": {"universe_id": str, "facility_id": str, "capacity": (int, float)},
    "LOCATION": {"universe_id": str, "hero_id": str, "latitude": (int, float), "longitude": (int, float)},
    "PORTAL_MANIFEST": {"transfer_id": str, "portal_id": str, "from": str, "to": str, "resource": str, "qty": (int, float)},
}


class SourceRegistry:
    def __init__(self):
        self.sources: dict[str, dict] = {"SIM-ENGINE": {"kinds": {"INCIDENT"}, "universes": "*"},
                                         "SHIELD-FIELD-OPS": {"kinds": {"INCIDENT"}, "universes": "*"},
                                         "HERO-TRACKER": {"kinds": {"LOCATION"}, "universes": "*"}}
        for uid in C.UNIVERSE_IDS:
            self.sources[f"SENSOR-GW-{uid}"] = {"kinds": {"INCIDENT"}, "universes": {uid}}
            self.sources[f"FAC-GW-{uid}"] = {"kinds": {"INVENTORY", "CAPACITY"}, "universes": {uid}}
            self.sources[f"PORTAL-{uid}"] = {"kinds": {"PORTAL_MANIFEST"}, "universes": {uid}}
        self.revoked: set[str] = set()
        self.suspended: dict[str, int] = {}


class Gate:
    def __init__(self, mv):
        self.mv = mv
        self.registry = SourceRegistry()
        self.buckets: dict[str, list[float]] = {}
        self.nonces: deque = deque(maxlen=50_000)
        self._nonce_set: set[str] = set()
        self.event_ids: set[str] = set()
        self.security_events: list[dict] = []
        self.quarantine: dict[str, dict] = {}
        self.stats = {"received": 0, "accepted": 0, "rejected": 0, "quarantined": 0, "rate_limited": 0}
        self._seq = 0
        self.violations: dict[str, int] = {}
        # every layer can be switched off in ATTACK MODE to show what each one prevents
        self.defenses = {k: True for k in C.DEFENSE_LAYERS}

    # ------------------------------------------------------------------ utils
    def _rate_ok(self, src: str) -> bool:
        now = time.monotonic()
        tokens, last = self.buckets.get(src, [C.RATE_LIMIT_BURST, now])
        tokens = min(C.RATE_LIMIT_BURST, tokens + (now - last) * C.RATE_LIMIT_PER_S)
        ok = tokens >= 1
        self.buckets[src] = [tokens - 1 if ok else tokens, now]
        return ok

    def _log(self, env: dict, outcome: str, reason: str, threat: str = "", entity: str = ""):
        self.stats[outcome.lower()] = self.stats.get(outcome.lower(), 0) + 1
        payload = env.get("payload") if isinstance(env.get("payload"), dict) else {}
        rec_id = payload.get("event_id") or payload.get("transfer_id") or payload.get("facility_id") \
            or payload.get("hero_id") or "?"
        uid = payload.get("universe_id") or payload.get("to") or ""
        self.mv.ledger.append(kind=env.get("kind", "?"), record_id=rec_id, source=env.get("source_id", "?"),
                              outcome=outcome, reason=reason, entity=entity or rec_id, universe=uid,
                              tick=self.mv.tick)
        if outcome != "ACCEPTED":
            self._seq += 1
            ev = {"sec_id": f"SEC-{self._seq:05d}", "tick": self.mv.tick, "kind": env.get("kind", "?"),
                  "source": env.get("source_id", "?"), "record_id": rec_id, "universe": uid,
                  "outcome": outcome, "reason": reason, "threat": threat, "entity": entity or rec_id}
            self.security_events.append(ev)
            del self.security_events[:-300]
            return ev
        return None

    def _check_schema(self, env) -> str | None:
        for k in ("source_id", "kind", "payload", "nonce", "ts", "signature"):
            if k not in env:
                return f"missing field '{k}'"
        if env["kind"] not in KINDS or not isinstance(env["payload"], dict):
            return "unknown message kind"
        for k, t in KINDS[env["kind"]].items():
            if not isinstance(env["payload"].get(k), t):
                return f"payload field '{k}' missing or wrong type"
        return None

    # --------------------------------------------------------------- pipeline
    def submit(self, env: dict, threat_hint: str = "") -> dict:
        """Returns {'outcome': ACCEPTED|REJECTED|QUARANTINED, 'reason': ...}."""
        self.stats["received"] += 1
        err = self._check_schema(env)
        if err:
            self._log(env, "REJECTED", f"schema: {err}", threat_hint)
            return {"outcome": "REJECTED", "reason": err}
        src, kind, p = env["source_id"], env["kind"], env["payload"]
        if self.defenses["rate_limit"] and self.registry.suspended.get(src, -1) >= self.mv.tick:
            self.stats["rejected"] += 1
            self.stats["rate_limited"] += 1
            return {"outcome": "REJECTED", "reason": "source suspended by circuit breaker"}
        if self.defenses["rate_limit"] and not self._rate_ok(src):
            self.stats["rate_limited"] += 1
            v = self.violations[src] = self.violations.get(src, 0) + 1
            if v == 20 and src in self.registry.sources:
                self.registry.suspended[src] = self.mv.tick + C.SUSPEND_TICKS
                self._log(env, "REJECTED", f"circuit breaker: {src} suspended for {C.SUSPEND_TICKS} ticks after "
                                           f"20 rate-limit violations (possible hijack)", threat_hint or "FLOOD", src)
            # rate-limited floods are counted, and only sampled into the logs to keep the ledger useful
            if self.stats["rate_limited"] % 25 == 1:
                self._log(env, "REJECTED", "rate limit exceeded (flood)", threat_hint or "FLOOD")
            else:
                self.stats["rejected"] += 1
            return {"outcome": "REJECTED", "reason": "rate limit exceeded"}
        reg = self.registry.sources.get(src)
        if reg is None or src in self.registry.revoked:
            self._log(env, "REJECTED", "unknown or revoked source", threat_hint or "IMPERSONATION")
            return {"outcome": "REJECTED", "reason": "unknown or revoked source"}
        if self.defenses["signature"] and not verify(env):
            self._log(env, "REJECTED", "HMAC signature invalid (forged or modified in transit)", threat_hint or "FORGERY")
            return {"outcome": "REJECTED", "reason": "bad signature"}
        if self.defenses["replay"] and abs(time.time() - float(env["ts"])) > C.MAX_CLOCK_SKEW_S:
            self._log(env, "REJECTED", "timestamp outside allowed window", threat_hint or "REPLAY")
            return {"outcome": "REJECTED", "reason": "stale timestamp"}
        if self.defenses["replay"] and env["nonce"] in self._nonce_set:
            self._log(env, "REJECTED", "nonce already seen (replayed message)", threat_hint or "REPLAY")
            return {"outcome": "REJECTED", "reason": "replay"}
        if len(self.nonces) == self.nonces.maxlen:
            self._nonce_set.discard(self.nonces[0])
        self.nonces.append(env["nonce"])
        self._nonce_set.add(env["nonce"])
        uid = p.get("universe_id") or p.get("from")
        if kind not in reg["kinds"] or (reg["universes"] != "*" and uid not in reg["universes"]):
            self._log(env, "REJECTED", f"source not authorised for {kind} in {uid}", threat_hint or "PRIVILEGE")
            return {"outcome": "REJECTED", "reason": "not authorised"}
        return getattr(self, f"_semantic_{kind.lower()}")(env, threat_hint)

    # ---------------------------------------------------------- per-kind checks
    def _semantic_incident(self, env, hint):
        p = env["payload"]
        us = self.mv.universes.get(p["universe_id"])
        if us is None:
            self._log(env, "REJECTED", "unknown universe", hint)
            return {"outcome": "REJECTED", "reason": "unknown universe"}
        if self.defenses["replay"] and p["event_id"] in self.event_ids:
            self._log(env, "REJECTED", "duplicate event_id", hint or "REPLAY")
            return {"outcome": "REJECTED", "reason": "duplicate"}
        if p["event_type"] not in C.EVENT_TYPES or not (0 < p["severity"] <= 1) or not (0.05 <= p["radius_km"] <= 2.0):
            self._log(env, "REJECTED", "values out of range", hint)
            return {"outcome": "REJECTED", "reason": "out of range"}
        x, y = lonlat_to_xy(p["longitude"], p["latitude"])
        if not us.in_bounds(x, y):
            self._log(env, "REJECTED", "coordinates outside the city boundary", hint or "SPOOFING")
            return {"outcome": "REJECTED", "reason": "out of bounds"}
        self.event_ids.add(p["event_id"])
        for inc in us.incidents.values():  # spatio-temporal de-duplication
            # A second report of the same event puts its epicentre inside that event's zone. Merely
            # overlapping zones are distinct events (a new strike next door must not be swallowed).
            if inc["status"] != "RESOLVED" and inc["event_type"] == p["event_type"] and \
                    ((inc["x"] - x) ** 2 + (inc["y"] - y) ** 2) ** 0.5 < inc["radius_km"] * 1000:
                inc["reports"] = inc.get("reports", 1) + 1
                self._log(env, "REJECTED", f"duplicate report of {inc['event_id']} (same type, epicentre inside its zone)",
                          hint or "DUPLICATE")
                return {"outcome": "REJECTED", "reason": f"duplicate of {inc['event_id']}"}
        ev = self.mv.bigdata.corroborate(us.id, x, y, p["radius_km"], p["event_type"])
        if not self.defenses["corroboration"]:
            self._log(env, "ACCEPTED", "ACCEPTED WITHOUT SENSOR CHECK (corroboration defence is OFF)")
            return {"outcome": "ACCEPTED", "reason": "corroboration disabled", "evidence": ev, "x": x, "y": y}
        if ev["corroborated"]:
            self._log(env, "ACCEPTED", f"signed + corroborated by {ev['sensors']} sensors (max z {ev['max_z']})")
            return {"outcome": "ACCEPTED", "reason": "corroborated", "evidence": ev, "x": x, "y": y}
        self.quarantine[p["event_id"]] = {"env": env, "kind": "INCIDENT", "since": self.mv.tick, "x": x, "y": y,
                                          "checks": 0, "hint": hint}
        self._log(env, "QUARANTINED", f"valid signature but NO sensor evidence ({ev['sensors']} anomalous sensors); "
                                      f"held for corroboration", hint or "UNCORROBORATED")
        return {"outcome": "QUARANTINED", "reason": "awaiting sensor corroboration", "evidence": ev}

    def recheck_quarantine(self):
        """Each tick: release corroborated reports, reject expired ones."""
        released = []
        for eid, q in list(self.quarantine.items()):
            if q["kind"] != "INCIDENT":
                continue
            p = q["env"]["payload"]
            ev = self.mv.bigdata.corroborate(p["universe_id"], q["x"], q["y"], p["radius_km"], p["event_type"])
            q["checks"] += 1
            if ev["corroborated"]:
                del self.quarantine[eid]
                self.mv.ledger.append(kind="INCIDENT", record_id=eid, source=q["env"]["source_id"], outcome="ACCEPTED",
                                      reason="released from quarantine: sensors now corroborate", entity=eid,
                                      universe=p["universe_id"], tick=self.mv.tick)
                released.append((q, ev))
            elif self.mv.tick - q["since"] >= C.CORROBORATION_TICKS:
                del self.quarantine[eid]
                self._log(q["env"], "REJECTED", f"no sensor corroboration after {C.CORROBORATION_TICKS} ticks: "
                                                f"probable fabricated report", q["hint"] or "DECEPTION")
        return released

    def _semantic_inventory(self, env, hint):
        p = env["payload"]
        us = self.mv.universes.get(p["universe_id"])
        fac = us.facilities.get(p["facility_id"]) if us else None
        if fac is None or p["resource_type"] not in fac["inventory"]:
            self._log(env, "REJECTED", "unknown facility/resource", hint)
            return {"outcome": "REJECTED", "reason": "unknown facility"}
        cur = fac["inventory"][p["resource_type"]]["available"]
        new = float(p["quantity_available"])
        if new < 0:
            self._log(env, "REJECTED", "negative inventory", hint or "TAMPERING", f"{p['facility_id']}/{p['resource_type']}")
            return {"outcome": "REJECTED", "reason": "negative"}
        verdict = self.mv.bigdata.inventory_plausible(us.id, p["facility_id"], p["resource_type"], cur, new,
                                                      fac["capacity"] if fac["facility_type"] == "WAREHOUSE" else None)
        ent = f"{p['facility_id']}/{p['resource_type']}"
        if not verdict["ok"] and self.defenses["plausibility"]:
            qid = f"Q-INV-{len(self.quarantine) + 1}-{self.mv.tick}"
            self.quarantine[qid] = {"env": env, "kind": "INVENTORY", "since": self.mv.tick, "checks": 0, "hint": hint}
            self._log(env, "QUARANTINED", f"anomalous change {cur:.0f} -> {new:.0f}: {verdict['why']}",
                      hint or "TAMPERING", ent)
            return {"outcome": "QUARANTINED", "reason": verdict["why"]}
        fac["inventory"][p["resource_type"]]["available"] = new
        self._log(env, "ACCEPTED", f"inventory {cur:.0f} -> {new:.0f} (z {verdict['z']})", entity=ent)
        return {"outcome": "ACCEPTED", "reason": "plausible"}

    def _semantic_capacity(self, env, hint):
        p = env["payload"]
        us = self.mv.universes.get(p["universe_id"])
        fac = us.facilities.get(p["facility_id"]) if us else None
        if fac is None:
            self._log(env, "REJECTED", "unknown facility", hint)
            return {"outcome": "REJECTED", "reason": "unknown facility"}
        new, base = float(p["capacity"]), fac["base_capacity"]
        if self.defenses["plausibility"] and (new < 0 or new > base * 1.15):
            qid = f"Q-CAP-{len(self.quarantine) + 1}-{self.mv.tick}"
            self.quarantine[qid] = {"env": env, "kind": "CAPACITY", "since": self.mv.tick, "checks": 0, "hint": hint}
            self._log(env, "QUARANTINED", f"capacity {fac['capacity']} -> {new:.0f} exceeds the registered physical "
                                          f"maximum {base} (+15%)", hint or "TAMPERING", p["facility_id"])
            return {"outcome": "QUARANTINED", "reason": "implausible capacity"}
        fac["capacity"] = int(new)
        self._log(env, "ACCEPTED", f"capacity -> {new:.0f}", entity=p["facility_id"])
        return {"outcome": "ACCEPTED", "reason": "plausible"}

    def _semantic_location(self, env, hint):
        p = env["payload"]
        us = self.mv.universes.get(p["universe_id"])
        h = us.heroes.get(p["hero_id"]) if us else None
        if h is None:
            self._log(env, "REJECTED", "unknown responder", hint)
            return {"outcome": "REJECTED", "reason": "unknown hero"}
        x, y = lonlat_to_xy(p["longitude"], p["latitude"])
        if not us.in_bounds(x, y):
            self._log(env, "REJECTED", "position outside the city", hint or "SPOOFING", p["hero_id"])
            return {"outcome": "REJECTED", "reason": "out of bounds"}
        dt_h = max(self.mv.tick - h["last_fix_tick"], 1) * C.SIM_MINUTES_PER_TICK / 60
        speed = ((x - h["x"]) ** 2 + (y - h["y"]) ** 2) ** 0.5 / 1000 / dt_h
        if self.defenses["plausibility"] and speed > h["max_speed_kmh"] * 1.2:
            self._log(env, "REJECTED", f"implied speed {speed:.0f} km/h > {h['max_speed_kmh']:.0f} km/h max for "
                                       f"{h['hero_name']}", hint or "SPOOFING", p["hero_id"])
            return {"outcome": "REJECTED", "reason": "impossible movement"}
        h["x"], h["y"], h["last_fix_tick"] = x, y, self.mv.tick
        self._log(env, "ACCEPTED", f"position fix ({speed:.0f} km/h)", entity=p["hero_id"])
        return {"outcome": "ACCEPTED", "reason": "plausible"}

    def _semantic_portal_manifest(self, env, hint):
        p = env["payload"]
        if p["from"] not in self.mv.universes or p["to"] not in self.mv.universes or p["qty"] <= 0:
            self._log(env, "REJECTED", "invalid manifest", hint)
            return {"outcome": "REJECTED", "reason": "invalid"}
        self._log(env, "ACCEPTED", f"portal manifest {p['qty']} {p['resource']} {p['from']}->{p['to']}",
                  entity=p["portal_id"])
        return {"outcome": "ACCEPTED", "reason": "verified"}
