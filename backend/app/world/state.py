"""In-memory world state for one universe, loaded from the generated dataset.

There is exactly one UniverseState per universe, owned by the Multiverse
object in sim/engine.py. Every module reads and mutates this one copy, so
there are never two conflicting versions of operational state.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import networkx as nx
from shapely.geometry import Point
from shapely.strtree import STRtree

from .. import config as C
from ..geo import metric_shape


def _features(path: Path):
    return json.loads(path.read_text())["features"]


class UniverseState:
    def __init__(self, meta: dict, data_dir: Path):
        self.meta = meta
        self.id = meta["id"]
        d = data_dir / self.id
        self.boundary = metric_shape(_features(d / "city_boundary.geojson")[0]["geometry"])
        self.river = metric_shape(_features(d / "river.geojson")[0]["geometry"])

        self.districts = {}
        for f in _features(d / "districts.geojson"):
            p = f["properties"]
            self.districts[p["district_id"]] = {**p, "geom": metric_shape(f["geometry"])}

        self.roads = {}
        self.graph = nx.Graph()
        for f in _features(d / "roads.geojson"):
            p = f["properties"]
            geom = metric_shape(f["geometry"])
            r = {**p, "geom": geom, "base_tt": p["travel_time_min"], "status": "OPEN", "risk": 0.0}
            self.roads[p["road_id"]] = r
            self.graph.add_edge(p["source_node"], p["target_node"], road_id=p["road_id"])
        self.node_xy = {}
        for r in self.roads.values():
            c = list(r["geom"].coords)
            self.node_xy[r["source_node"]] = c[0]
            self.node_xy[r["target_node"]] = c[-1]
        self._node_ids = list(self.node_xy)
        self._node_tree = STRtree([Point(self.node_xy[n]) for n in self._node_ids])

        self.cells = {}
        for f in _features(d / "population_grids.geojson"):
            p = f["properties"]
            g = metric_shape(f["geometry"])
            c = g.centroid
            self.cells[p["grid_id"]] = {
                **p, "geom": g, "x": c.x, "y": c.y, "base_population": p["population"],
                "base_vulnerable": p["vulnerable_population"], "status": "SAFE", "intensity": 0.0,
                "node_id": self.nearest_node(c.x, c.y), "evacuated": 0,
            }

        self.facilities = {}
        for f in _features(d / "facilities.geojson"):
            p = f["properties"]
            g = metric_shape(f["geometry"])
            self.facilities[p["facility_id"]] = {**p, "geom": g, "x": g.x, "y": g.y,
                                                 "base_capacity": p["capacity"], "inventory": {}, "patients_in": 0}
        with open(d / "resources.csv") as fh:
            for row in csv.DictReader(fh):
                fac = self.facilities[row["facility_id"]]
                fac["inventory"][row["resource_type"]] = {
                    "inventory_id": row["inventory_id"], "available": float(row["quantity_available"]),
                    "reserved": 0.0, "unit": row["unit"],
                }

        self.heroes = {}
        with open(d / "superheroes.csv") as fh:
            from ..geo import lonlat_to_xy
            for row in csv.DictReader(fh):
                x, y = lonlat_to_xy(float(row["longitude"]), float(row["latitude"]))
                self.heroes[row["hero_id"]] = {
                    **row, "x": x, "y": y, "capabilities": row["capabilities"].split("|"),
                    "max_speed_kmh": float(row["max_speed_kmh"]),
                    "deployment_range_km": float(row["deployment_range_km"]),
                    "availability": "AVAILABLE", "active_assignment_id": "", "missions": 0,
                    "last_fix_tick": 0,
                }

        self._cell_ids = list(self.cells)
        self.cell_tree = STRtree([self.cells[c]["geom"] for c in self._cell_ids])
        self._road_ids = list(self.roads)
        self.road_tree = STRtree([self.roads[r]["geom"] for r in self._road_ids])

        # dynamic operational state
        self.incidents: dict[str, dict] = {}   # accepted physical incidents
        self.ground_truth: list[dict] = []     # what is REALLY happening (drives sensors)
        self.evacuations: dict[str, dict] = {} # committed evacuation movements
        self.shipments: dict[str, dict] = {}   # committed supply deliveries
        self.hero_missions: dict[str, dict] = {}
        self.plan: dict = {"evacuation": [], "allocation": [], "summary": {}}
        self.notifications: list[dict] = []
        self.zh_reserved: dict[str, int] = {}  # places/beds booked by a Zero Hour operation (served first)
        self.zh_priority: set[str] = set()     # facilities absorbing a collapsed sanctuary
        self.version = 0

    # ----------------------------------------------------------------- helpers
    def nearest_node(self, x: float, y: float) -> str:
        return self._node_ids[self._node_tree.nearest(Point(x, y))]

    def cells_hit(self, geom):
        return [self._cell_ids[i] for i in self.cell_tree.query(geom, predicate="intersects")]

    def roads_hit(self, geom):
        return [self._road_ids[i] for i in self.road_tree.query(geom, predicate="intersects")]

    def district_of(self, x: float, y: float):
        p = Point(x, y)
        for did, d in self.districts.items():
            if d["geom"].covers(p):
                return did
        return None

    def in_bounds(self, x: float, y: float) -> bool:
        return self.boundary.covers(Point(x, y))

    def notify(self, tick: int, kind: str, text: str):
        self.notifications.append({"tick": tick, "kind": kind, "text": text})
        del self.notifications[:-60]

    def bump(self):
        self.version += 1

    @property
    def population(self) -> int:
        return int(sum(c["population"] for c in self.cells.values()))

    def vulnerable_share(self) -> float:
        pop = sum(c["population"] for c in self.cells.values())
        return sum(c["vulnerable_population"] for c in self.cells.values()) / max(pop, 1)

    def incidents_active(self) -> bool:
        return any(i["status"] == "ACTIVE" for i in self.incidents.values())
