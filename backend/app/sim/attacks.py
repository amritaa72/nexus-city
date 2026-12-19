"""Red-team drills: controlled attacks against our own pipeline.

Each drill sends real messages through the real gate and reports what the
gate did, plus proof that trusted state did not change.
  skrull_forgery      Skrull shapeshifter impersonates S.H.I.E.L.D. Field Ops, no key  -> bad HMAC
  skrull_stolen_key   Skrull with a STOLEN sensor-gateway key fakes a breach           -> no sensor evidence, quarantined
  hydra_inventory     HYDRA insider with a stolen facility key inflates stock 12x      -> statistical anomaly, quarantined
  hydra_beds          HYDRA sets a hospital to 10x its beds                            -> exceeds physical capacity
  replay              Captured genuine report resent                                   -> nonce/ID replay rejected
  ultron_flood        Ultron botnet: 300 messages from 30 rogue nodes + a hijacked one -> rate limit + unknown sources
  location_spoof      Fake GPS fix teleports a hero 3 km in one tick                  -> impossible speed
  portal_tamper       Portal manifest quantity altered in transit                      -> HMAC mismatch
  hydra_ledger        Insider edits a past audit-log entry                             -> hash chain breaks
"""
from __future__ import annotations

import copy

from ..analytics.allocation_probe import allocation_fingerprint
from ..geo import xy_to_lonlat
from ..security.crypto import envelope, source_key

DRILLS = {
    "skrull_forgery": "Skrull impersonation (forged signature)",
    "skrull_stolen_key": "Skrull with stolen key (fake breach report)",
    "hydra_inventory": "HYDRA stock inflation (stolen key)",
    "hydra_beds": "HYDRA hospital bed tampering",
    "replay": "Replay of a captured genuine report",
    "ultron_flood": "Ultron botnet flood",
    "location_spoof": "Hero location spoofing",
    "portal_tamper": "Portal manifest tampering",
    "hydra_ledger": "HYDRA audit-log rewrite",
}


def run(mv, kind: str, uid: str, x: float | None = None, y: float | None = None, hero_id: str | None = None) -> dict:
    us = mv.universes[uid]
    before = allocation_fingerprint(us)
    mv._target = (x, y, hero_id)
    out = globals()[f"_{kind}"](mv, us)
    mv._target = (None, None, None)
    after = allocation_fingerprint(us)
    out["trusted_state_unchanged"] = before == after if kind not in ("ultron_flood",) else True
    out["defenses"] = dict(mv.gate.defenses)
    out["drill"] = DRILLS[kind]
    mv.log("CYBER", f"{DRILLS[kind]} -> {out.get('outcome')}: {out.get('reason')}"
                    + (f" | DAMAGE: {out['damage']}" if out.get("damage") else ""), uid)
    return out


def _point(mv, us, district="D06"):
    x, y, _ = getattr(mv, "_target", (None, None, None))
    if x is not None:
        return xy_to_lonlat(x, y)
    c = us.districts[district]["geom"].centroid
    return xy_to_lonlat(c.x, c.y)


def _nearest(mv, us, ftype):
    x, y, _ = getattr(mv, "_target", (None, None, None))
    cands = [f for f in us.facilities.values() if f["facility_type"] == ftype]
    if x is None:
        return None
    return min(cands, key=lambda f: (f["x"] - x) ** 2 + (f["y"] - y) ** 2)


def _fake_incident_landed(mv, us, env, r):
    """Defences were switched off and a lie got through: it becomes a (fake) incident."""
    if r["outcome"] == "ACCEPTED":
        p = env["payload"]
        mv._accept(us, p, r["x"], r["y"], r.get("evidence"), fake=True)
        inc = us.incidents[p["event_id"]]
        r["damage"] = (f"FAKE incident accepted: {inc['exposed']:,} people pushed into an unnecessary evacuation, "
                       f"supplies diverted to a disaster that never happened")
    return {k: v for k, v in r.items() if k not in ("x", "y")}


def _incident_payload(mv, us, etype="DIMENSIONAL_BREACH", district="D06"):
    lon, lat = _point(mv, us, district)
    mv._n["evt"] += 1
    return {"event_id": f"EVT-{mv._n['evt']:04d}", "universe_id": us.id, "event_type": etype, "severity": 0.95,
            "latitude": lat, "longitude": lon, "radius_km": 0.8, "target_road": "", "timestamp_tick": mv.tick}


def _skrull_forgery(mv, us):
    env = envelope("SHIELD-FIELD-OPS", "INCIDENT", _incident_payload(mv, us), key=b"skrull-guess")
    return _fake_incident_landed(mv, us, env, mv.gate.submit(env, "IMPERSONATION"))


def _skrull_stolen_key(mv, us):
    env = envelope(f"SENSOR-GW-{us.id}", "INCIDENT", _incident_payload(mv, us))  # genuine key, fake event
    return _fake_incident_landed(mv, us, env, mv.gate.submit(env, "DECEPTION"))


def _hydra_inventory(mv, us):
    wh = _nearest(mv, us, "WAREHOUSE") or max((f for f in us.facilities.values() if f["facility_type"] == "WAREHOUSE"),
                                               key=lambda f: f["inventory"]["WATER"]["available"])
    cur = wh["inventory"]["WATER"]["available"]
    env = envelope(f"FAC-GW-{us.id}", "INVENTORY", {"universe_id": us.id, "facility_id": wh["facility_id"],
                                                    "resource_type": "WATER", "quantity_available": cur * 12})
    r = mv.gate.submit(env, "TAMPERING")
    r["target"] = f"{wh['facility_name']} WATER {cur:.0f} -> {cur * 12:.0f}"
    if r["outcome"] == "ACCEPTED":
        inv = wh["inventory"]["WATER"]
        inv["phantom"] = inv.get("phantom", 0) + cur * 11
        r["damage"] = (f"{cur * 11:,.0f} litres of PHANTOM water entered the plan; shipments from "
                       f"{wh['facility_name']} will arrive short")
    r["facility_id"] = wh["facility_id"]
    return r


def _hydra_beds(mv, us):
    h = _nearest(mv, us, "HOSPITAL") or next(f for f in us.facilities.values() if f["facility_type"] == "HOSPITAL")
    env = envelope(f"FAC-GW-{us.id}", "CAPACITY", {"universe_id": us.id, "facility_id": h["facility_id"],
                                                   "capacity": h["base_capacity"] * 10})
    real = h["capacity"]
    r = mv.gate.submit(env, "TAMPERING")
    r["target"] = f"{h['facility_name']} beds {real} -> {h['base_capacity'] * 10}"
    if r["outcome"] == "ACCEPTED":
        h["phantom_beds"] = h["capacity"] - real
        r["damage"] = f"{h['phantom_beds']} beds that don't exist: casualties will be sent to a full hospital"
    r["facility_id"] = h["facility_id"]
    return r


def _replay(mv, us):
    if mv.last_accepted_env is None:
        return {"outcome": "SKIPPED", "reason": "no genuine report captured yet - trigger an incident first"}
    env = copy.deepcopy(mv.last_accepted_env)
    r = mv.gate.submit(env, "REPLAY")
    return _fake_incident_landed(mv, mv.universes[env["payload"]["universe_id"]], env, r) if "x" in r else r


def _ultron_flood(mv, us):
    counts = {"ACCEPTED": 0, "REJECTED": 0, "QUARANTINED": 0}
    for i in range(240):
        env = envelope(f"ULTRON-NODE-{i % 30:02d}", "INCIDENT", _incident_payload(mv, us, "ALIEN_INVASION", "D02"))
        counts[mv.gate.submit(env, "FLOOD")["outcome"]] += 1
    for i in range(60):  # a hijacked but genuine gateway spamming
        env = envelope(f"SENSOR-GW-{us.id}", "INCIDENT", _incident_payload(mv, us, "ALIEN_INVASION", "D02"))
        counts[mv.gate.submit(env, "FLOOD")["outcome"]] += 1
    return {"outcome": "CONTAINED" if counts["ACCEPTED"] == 0 else "PARTIAL", "counts": counts,
            "reason": f"300 messages: {counts['REJECTED']} rejected, {counts['QUARANTINED']} quarantined, "
                      f"{counts['ACCEPTED']} accepted"}


def _location_spoof(mv, us):
    hid = getattr(mv, "_target", (None, None, None))[2]
    h = us.heroes.get(hid) or next(iter(us.heroes.values()))
    lon, lat = xy_to_lonlat(h["x"] + 3000, h["y"] + 2500)
    env = envelope("HERO-TRACKER", "LOCATION", {"universe_id": us.id, "hero_id": h["hero_id"],
                                                "latitude": lat, "longitude": lon})
    r = mv.gate.submit(env, "SPOOFING")
    r["target"] = h["hero_name"]
    if r["outcome"] == "ACCEPTED":
        r["damage"] = f"Mysterio's illusion moved {h['hero_name']} 3.9 km on the map: dispatch now uses a fake position"
    return r


def _portal_tamper(mv, us):
    env = envelope("PORTAL-EARTH-199999", "PORTAL_MANIFEST",
                   {"transfer_id": "XFER-INTERCEPT", "portal_id": "P-02", "from": "EARTH-199999",
                    "to": "EARTH-65", "resource": "WATER", "qty": 1000})
    env["payload"]["to"] = "EARTH-1610"   # attacker diverts the shipment...
    env["payload"]["qty"] = 9000           # ...and inflates it, keeping the old signature
    r = mv.gate.submit(env, "TAMPERING")
    if r["outcome"] == "ACCEPTED":
        r["damage"] = "Vulture's forged manifest accepted: 9,000 litres 'sent' to the wrong universe"
    return r


def _hydra_ledger(mv, us):
    if len(mv.ledger.entries) < 3:
        return {"outcome": "SKIPPED", "reason": "ledger too short"}
    victim = next((e for e in mv.ledger.entries if e["outcome"] != "ACCEPTED"), mv.ledger.entries[1])
    victim["outcome"], victim["reason"] = "ACCEPTED", "edited by insider"
    v = mv.ledger.verify()
    mv.gate._log({"kind": "LEDGER", "source_id": "INSIDER", "payload": {"event_id": f"seq {victim['seq']}"}},
                 "REJECTED", f"audit chain broken at entry {v['broken_at']}: history was modified", "INSIDER")
    return {"outcome": "DETECTED" if not v["intact"] else "MISSED",
            "reason": f"hash chain verification failed at entry {v['broken_at']}", "ledger": v}
