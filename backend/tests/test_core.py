import math

from app.analytics.allocation_probe import allocation_fingerprint
from app.geo import xy_to_lonlat
from app.gis.spatial import assess, danger_zone
from app.ops.allocation import jain, water_fill
from app.routing.router import route
from app.security.crypto import envelope
from app.sim import attacks

U = "EARTH-1610"


def centre(us, did):
    c = us.districts[did]["geom"].centroid
    return xy_to_lonlat(c.x, c.y)


# ---------------------------------------------------------------- GIS
def test_buffer_is_metric(mv):
    inc = {"x": 585000.0, "y": 4502000.0, "radius_km": 0.5, "severity": 1.0}
    assert abs(danger_zone(inc).area - math.pi * 500 ** 2) / (math.pi * 500 ** 2) < 0.01


def test_point_in_polygon_and_intersection(mv):
    us = mv.universes[U]
    c = us.districts["D01"]["geom"].centroid
    assert us.district_of(c.x, c.y) == "D01"
    inc = {"x": c.x, "y": c.y, "radius_km": 0.5, "severity": 0.9, "event_type": "DIMENSIONAL_BREACH"}
    a = assess(us, inc)
    assert a["exposed"] > 0 and "D01" in a["districts"]
    assert a["exposed"] <= sum(us.cells[k]["population"] for k in a["cells"])
    zone = danger_zone(inc)
    assert all(us.roads[r]["geom"].intersects(zone) for r in a["roads"])


# ------------------------------------------------------------ routing
def test_blocked_roads_are_never_used(mv):
    us = mv.universes[U]
    r1 = route(us, "N0000", "N2020")
    saved = {rid: us.roads[rid]["status"] for rid in r1["roads"][:3]}
    for rid in saved:
        us.roads[rid]["status"] = "BLOCKED"
    r2 = route(us, "N0000", "N2020")
    assert r2 is not None and not set(saved) & set(r2["roads"])
    for rid, s in saved.items():
        us.roads[rid]["status"] = s


def test_no_path_reported(mv):
    us = mv.universes[U]
    edges = list(us.graph.edges("N0000", data=True))
    for _, _, d in edges:
        us.roads[d["road_id"]]["status"] = "BLOCKED"
    assert route(us, "N0000", "N2020") is None
    for _, _, d in edges:
        us.roads[d["road_id"]]["status"] = "OPEN"


# --------------------------------------------------------- allocation
def test_water_fill_respects_constraints():
    d = {"a": 100, "b": 50, "c": 10}
    w = {"a": 1, "b": 1, "c": 1}
    x = water_fill(d, w, 90)
    assert abs(sum(x.values()) - 90) < 1e-6
    assert all(x[k] <= d[k] + 1e-9 for k in d)
    assert x["c"] == 10 and abs(x["a"] - x["b"]) < 1e-6  # max-min: small need met, rest split evenly
    assert water_fill(d, w, 1000) == d


def test_weights_favour_vulnerable():
    x = water_fill({"shelter": 100, "hospital": 100}, {"shelter": 1, "hospital": 3}, 100)
    assert x["hospital"] == 3 * x["shelter"]


def test_jain_bounds():
    assert jain([1, 1, 1]) == 1.0 and jain([1, 0, 0]) < 0.5


def test_allocation_never_exceeds_stock(mv):
    us = mv.universes[U]
    for item in us.plan["allocation"]:
        inv = us.facilities[item["source"]]["inventory"][item["resource"]]
        assert item["qty"] <= inv["available"] - inv["reserved"] + 1e-6


# ----------------------------------------------------------- security
def test_forged_signature_rejected(mv):
    assert attacks.run(mv, "skrull_forgery", U)["outcome"] == "REJECTED"


def test_tampered_inventory_cannot_affect_allocation(mv):
    us = mv.universes[U]
    before = allocation_fingerprint(us)
    r = attacks.run(mv, "hydra_inventory", U)
    assert r["outcome"] == "QUARANTINED"
    assert allocation_fingerprint(us) == before
    mv.replan(U)
    for item in us.plan["allocation"]:
        inv = us.facilities[item["source"]]["inventory"][item["resource"]]
        assert item["qty"] <= inv["available"]


def test_bed_inflation_quarantined(mv):
    assert attacks.run(mv, "hydra_beds", U)["outcome"] == "QUARANTINED"


def test_location_spoof_and_portal_tamper_rejected(mv):
    assert attacks.run(mv, "location_spoof", U)["outcome"] == "REJECTED"
    assert attacks.run(mv, "portal_tamper", U)["outcome"] == "REJECTED"


def test_fake_incident_quarantined_then_rejected(mv):
    r = attacks.run(mv, "skrull_stolen_key", U)
    assert r["outcome"] == "QUARANTINED"
    n = len(mv.universes[U].incidents)
    for _ in range(4):
        mv.step()
    assert len(mv.universes[U].incidents) == n  # never became a physical incident
    assert any(e["threat"] == "DECEPTION" and e["outcome"] == "REJECTED" for e in mv.gate.security_events)


def test_genuine_incident_accepted_and_replay_rejected(mv):
    us = mv.universes[U]
    lon, lat = centre(us, "D05")
    r = mv.trigger_incident(U, "DIMENSIONAL_BREACH", lon, lat, 0.9, 0.5)
    assert r["outcome"] == "ACCEPTED"
    assert attacks.run(mv, "replay", U)["outcome"] == "REJECTED"


def test_ledger_detects_rewrite():
    from app.security.ledger import Ledger
    led = Ledger()
    for i in range(5):
        led.append(kind="X", record_id=str(i), outcome="REJECTED")
    assert led.verify()["intact"]
    led.entries[2]["outcome"] = "ACCEPTED"
    assert led.verify() == {"intact": False, "broken_at": 2, "length": 5}


def test_unknown_source_and_bad_schema(mv):
    env = envelope("ULTRON-NODE-01", "INCIDENT", {"event_id": "X"})
    assert mv.gate.submit(env)["outcome"] == "REJECTED"
