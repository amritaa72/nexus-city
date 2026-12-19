"""Validate the generated multiverse dataset. Exit code 1 on any failure."""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import networkx as nx  # noqa: E402
from shapely.geometry import shape  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

from app import config as C  # noqa: E402
from app.world.state import UniverseState  # noqa: E402

fails, checks = [], 0


def check(cond, msg):
    global checks
    checks += 1
    if not cond:
        fails.append(msg)


for u in C.UNIVERSES:
    uid, d = u["id"], C.GENERATED_DIR / u["id"]
    us = UniverseState(u, C.GENERATED_DIR)
    tag = f"[{uid}]"
    # geometry validity + containment
    check(us.boundary.is_valid, f"{tag} boundary invalid")
    polys = [x["geom"] for x in us.districts.values()]
    check(len(polys) == 6 and all(p.is_valid for p in polys), f"{tag} district polygons invalid")
    overlap = sum(a.intersection(b).area for i, a in enumerate(polys) for b in polys[i + 1:])
    check(overlap / us.boundary.area < 1e-4, f"{tag} districts overlap by {overlap:.1f} m2")
    gap = abs(unary_union(polys).area - us.boundary.area)
    check(gap / us.boundary.area < 1e-4, f"{tag} districts do not tile the city (gap {gap:.0f} m2)")
    for cid, c in us.cells.items():
        check(c["geom"].is_valid, f"{tag} cell {cid} invalid")
        homes = [k for k, x in us.districts.items() if x["geom"].buffer(0.5).contains(c["geom"])]
        check(homes == [c["district_id"]], f"{tag} cell {cid} not inside exactly its district ({homes})")
        check(c["population"] >= 0 and c["vulnerable_population"] <= c["population"], f"{tag} cell {cid} bad population")
    # roads + graph
    G = us.graph
    check(nx.is_connected(G), f"{tag} road graph not connected")
    check(500 <= len(us.roads) <= 1000, f"{tag} road count {len(us.roads)} outside 500-1000")
    for rid, r in us.roads.items():
        check(r["source_node"] in us.node_xy and r["target_node"] in us.node_xy, f"{tag} road {rid} dangling")
        check(r["length_m"] > 0 and r["travel_time_min"] > 0, f"{tag} road {rid} bad length/time")
    check(200 <= len(us.cells) <= 400, f"{tag} cell count {len(us.cells)} outside 200-400")
    # facilities
    check(40 <= len(us.facilities) <= 60, f"{tag} facility count {len(us.facilities)}")
    for fid, f in us.facilities.items():
        check(us.boundary.contains(f["geom"]), f"{tag} {fid} outside city")
        check(us.district_of(f["x"], f["y"]) is not None, f"{tag} {fid} in no district")
        nx_, ny_ = us.node_xy[f["node_id"]]
        check(((nx_ - f["x"]) ** 2 + (ny_ - f["y"]) ** 2) ** 0.5 < 40, f"{tag} {fid} not near its road node")
        check(not us.river.contains(f["geom"]), f"{tag} {fid} in the river")
    # inventories
    with open(d / "resources.csv") as fh:
        rows = list(csv.DictReader(fh))
    ids = [r["inventory_id"] for r in rows]
    check(len(ids) == len(set(ids)), f"{tag} duplicate inventory ids")
    for r in rows:
        check(r["facility_id"] in us.facilities, f"{tag} {r['inventory_id']} unknown facility")
        check(float(r["quantity_available"]) >= 0, f"{tag} {r['inventory_id']} negative")
        check(r["unit"] == C.RESOURCE_UNITS[r["resource_type"]], f"{tag} {r['inventory_id']} wrong unit")
        check(r["universe_id"] == uid, f"{tag} {r['inventory_id']} wrong universe")
    # universe ids + duplicates across geojson
    for name in ("roads", "population_grids", "facilities", "districts"):
        feats = json.loads((d / f"{name}.geojson").read_text())["features"]
        check(all(f["properties"]["universe_id"] == uid for f in feats), f"{tag} {name} wrong universe id")
        key = {"roads": "road_id", "population_grids": "grid_id", "facilities": "facility_id", "districts": "district_id"}[name]
        keys = [f["properties"][key] for f in feats]
        check(len(keys) == len(set(keys)), f"{tag} duplicate {key}")
        lon, lat = feats[0]["geometry"]["coordinates"][0] if name == "roads" else (None, None)
        if name == "roads":
            check(-75 < lon < -73 and 40 < lat < 41.5, f"{tag} roads not in lon,lat order")
    for h in us.heroes.values():
        check(us.in_bounds(h["x"], h["y"]), f"{tag} hero {h['hero_id']} outside city")

with open(C.GENERATED_DIR / "portals.csv") as fh:
    for p in csv.DictReader(fh):
        check(p["source_universe_id"] in C.UNIVERSE_IDS and p["destination_universe_id"] in C.UNIVERSE_IDS,
              f"portal {p['portal_id']} references unknown universe")

print(f"{checks} checks, {len(fails)} failures")
for f in fails[:50]:
    print("FAIL", f)
sys.exit(1 if fails else 0)
