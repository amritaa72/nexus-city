"""ZERO HOUR: collapse of a primary sanctuary (Problem Statement 02 crisis)."""
from collections import Counter

from app.geo import xy_to_lonlat

U = "EARTH-1610"


def _run(mv, n=60):
    for _ in range(n):
        mv.step()


def test_zero_hour_plan_respects_capacity_and_priority(fresh_mv):
    mv = fresh_mv
    r = mv.start_zero_hour(U)
    assert r["ok"], r
    op, us = mv.zero_hour[U], mv.universes[U]
    fid = op["sanctuary"]
    assert us.facilities[fid]["operational_status"] == "OFFLINE"
    tri = Counter(p["triage"] for p in op["people"])
    assert tri["GREEN"] == 23 and tri["RED"] + tri["YELLOW"] == 77
    # nearest hospital had only 23 free beds: exactly 23 go there, highest priority first
    nh = op["nearest_hospital"]
    to_nh = [p for p in op["people"] if p["dest"] == nh]
    assert len(to_nh) == 23
    head = next(p for p in op["people"] if p["condition"] == "Severe head injury")
    assert head["dest"] == nh and head["arrive"] == min(p["arrive"] for p in op["people"] if p["triage"] == "RED")
    # GREEN never goes to a hospital, RED never to a medical centre
    for p in op["people"]:
        t = us.facilities[p["dest"]]["facility_type"]
        assert (t == "SHELTER") == (p["triage"] == "GREEN")
        if p["triage"] == "RED":
            assert t == "HOSPITAL"
    # cars carry at most seats-1 passengers (one seat is the driver); RED rides alone
    for t in op["trips"]:
        n = len(t["people"]) + sum(g["people"] for g in op["stranded"] if g["id"] in t["stops"])
        if t["type"] == "CAR":
            assert n <= op["inputs"]["car_seats"] - 1
        if "RED" in t["triage"]:
            assert len(t["people"]) == 1
        assert t["verified"]  # every driver order is signed and verifies
    # triage beats first-come-first-served for the most critical patient
    tv = op["compare"]["triage_vs_fifo"]
    assert tv["triage"]["head_injury_min"] < tv["fifo"]["head_injury_min"]
    # the revised normal plan sends nobody to the collapsed sanctuary
    assert all(i["dest"] != fid for i in us.plan["evacuation"])
    assert op["compare"]["nearest_hospital_only"]["over_capacity"] == 54


def test_zero_hour_completes_without_overfilling(fresh_mv):
    mv = fresh_mv
    mv.start_zero_hour(U)
    op, us = mv.zero_hour[U], mv.universes[U]
    _run(mv, 40)
    assert op["status"] == "COMPLETE"
    assert all(p["status"] == "ARRIVED" for p in op["people"])
    assert sum(us.zh_reserved.values()) == 0
    for f in us.facilities.values():
        if f["facility_type"] in ("SHELTER", "HOSPITAL", "MEDICAL_CENTRE") and f["operational_status"] != "OFFLINE":
            assert f["current_occupancy"] <= f["base_capacity"]


def test_zero_hour_replans_when_attacked_in_parallel(fresh_mv):
    mv = fresh_mv
    mv.start_zero_hour(U)
    op, us = mv.zero_hour[U], mv.universes[U]
    _run(mv, 2)
    nh = us.facilities[op["nearest_hospital"]]
    lon, lat = xy_to_lonlat(nh["x"], nh["y"])
    res = mv.trigger_incident(U, "ALIEN_INVASION", lon, lat, 0.9, 0.4)
    assert res["outcome"] == "ACCEPTED"
    assert op["revisions"] >= 1
    now = (mv.tick - op["t0"]) * 5
    # nobody still waiting is sent to the hospital that is now in a war zone
    for p in op["people"]:
        if p["status"] == "WAITING":
            assert p["dest"] != op["nearest_hospital"]
    _run(mv, 60)
    assert op["status"] == "COMPLETE"
