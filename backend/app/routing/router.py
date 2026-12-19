"""Threat-aware routing on the road graph (NetworkX Dijkstra).

edge cost = travel_time / TT_REF * (1 + BETA * risk)  -- dimensionless.
BLOCKED roads are removed from the search entirely (weight None), never
just made expensive. DAMAGED roads drive slower.
"""
from __future__ import annotations

import networkx as nx
from shapely.geometry import LineString

from .. import config as C

TT_REF = 0.3  # minutes, about one block


def edge_tt(r: dict) -> float:
    return r["base_tt"] / (C.DAMAGED_SPEED_FACTOR if r["status"] == "DAMAGED" else 1.0)


def _weight(us, avoid_risk: bool = True):
    def w(u, v, data):
        r = us.roads[data["road_id"]]
        if r["status"] == "BLOCKED":
            return None
        tt = edge_tt(r)
        return tt / TT_REF * (1.0 + (C.ROUTE_RISK_BETA * r["risk"] if avoid_risk else 0.0))
    return w


def costs_from(us, source_node: str) -> dict:
    """Cost to every reachable node from one source (graph is undirected)."""
    return nx.single_source_dijkstra_path_length(us.graph, source_node, weight=_weight(us))


def route(us, a: str, b: str, avoid_risk: bool = True) -> dict | None:
    try:
        cost, path = nx.single_source_dijkstra(us.graph, a, b, weight=_weight(us, avoid_risk))
    except nx.NetworkXNoPath:
        return None
    return describe(us, path, cost)


def describe(us, path: list[str], cost: float | None = None) -> dict:
    roads, tt, risk = [], 0.0, 0.0
    for u, v in zip(path, path[1:]):
        r = us.roads[us.graph[u][v]["road_id"]]
        roads.append(r["road_id"])
        tt += edge_tt(r)
        risk = max(risk, r["risk"])
    coords = [us.node_xy[n] for n in path]
    return {"nodes": path, "roads": roads, "travel_min": round(tt, 2), "max_risk": round(risk, 3),
            "cost": round(cost, 3) if cost is not None else None,
            "line": LineString(coords) if len(coords) > 1 else None}


def path_is_open(us, roads: list[str]) -> bool:
    return all(us.roads[r]["status"] != "BLOCKED" for r in roads)


def compare(us, a: str, b: str) -> dict | None:
    """The recommended (threat-aware) route vs the naive fastest route, with the reason."""
    rec = route(us, a, b, True)
    if rec is None:
        return None
    fast = route(us, a, b, False)
    same = fast is not None and fast["roads"] == rec["roads"]
    if same:
        why = "The fastest route is already the safest, so take it."
    else:
        why = (f"Recommended adds {rec['travel_min'] - fast['travel_min']:+.1f} min but peak threat drops "
               f"{fast['max_risk']:.2f} -> {rec['max_risk']:.2f}: it avoids the danger halo.")
    return {"recommended": rec, "fastest": fast, "same": same, "why": why}
