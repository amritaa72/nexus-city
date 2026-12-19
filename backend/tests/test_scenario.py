"""End-to-end: the five-event demo story, deterministic."""
from app.sim.engine import Multiverse


def test_operation_last_sanctuary():
    mv = Multiverse()
    mv.start_scenario()
    for _ in range(34):
        mv.step()
    us = mv.universes["EARTH-1610"]
    kinds = [f["kind"] for f in mv.feed]
    texts = " ".join(f["text"] for f in mv.feed)
    # Event 1 + 4: genuine incidents accepted with real spatial impact
    accepted = [i for i in us.incidents.values()]
    assert len(accepted) >= 3 and all(i["exposed"] >= 0 for i in accepted)
    assert any(i["event_type"] == "DIMENSIONAL_BREACH" and i["exposed"] > 1000 for i in accepted)
    # Event 2: collapse accepted and committed movements rerouted or reported
    assert any(i["event_type"] == "INFRASTRUCTURE_COLLAPSE" for i in accepted)
    assert "REROUTE" in kinds
    # Event 3: tamper quarantined; fake breach never became an incident
    assert any(e["threat"] == "TAMPERING" and e["outcome"] == "QUARANTINED" for e in mv.gate.security_events)
    assert any(e["threat"] == "DECEPTION" and e["outcome"] == "REJECTED" for e in mv.gate.security_events)
    # Event 5: heroes dispatched, never double-assigned
    missions = [m for u in mv.universes.values() for m in u.hero_missions.values() if m["status"] != "COMPLETED"]
    assert len({m["hero_id"] for m in missions}) == len(missions)
    assert "AVENGERS" in kinds
    # multiverse: refugees or relief crossed portals
    assert "PORTAL" in kinds
    # Ultron flood contained
    assert "300 rejected" in texts or "0 accepted" in texts
    # invariants
    for u in mv.universes.values():
        for f in u.facilities.values():
            for r, v in f["inventory"].items():
                assert v["available"] >= -1e-6, (u.id, f["facility_id"], r)
                assert v["reserved"] >= -1e-6
        assert all(c["population"] >= 0 for c in u.cells.values())
    assert mv.ledger.verify()["intact"]
