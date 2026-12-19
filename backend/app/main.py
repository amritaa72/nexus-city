"""FastAPI server: REST + WebSocket for the S.H.I.E.L.D. command centre.

All handlers are async and run on the event-loop thread, the same thread as
the simulation ticker, so the single world state is never mutated by two
threads at once.

Run:  uvicorn app.main:app --port 8000   (from backend/)
"""
from __future__ import annotations

import asyncio
import contextlib
import time
import traceback

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config as C
from . import serialize as S
from .sim import attacks
from .sim.engine import Multiverse

mv: Multiverse | None = None
clients: set[WebSocket] = set()


def role_of(token: str | None) -> str | None:
    return C.ROLE_TOKENS.get(token or "")


def require(*roles):
    def dep(x_shield_token: str | None = Header(default=None)):
        role = role_of(x_shield_token)
        if role is None:
            raise HTTPException(401, "S.H.I.E.L.D. clearance token required")
        if roles and role not in roles:
            raise HTTPException(403, f"Role {role} lacks clearance for this action")
        return role
    return dep


ANY = require()
COMMAND = require("DIRECTOR", "FIELD_COMMANDER")
DIRECTOR = require("DIRECTOR")


async def ticker():
    while True:
        await asyncio.sleep(getattr(mv, "tick_seconds", C.TICK_SECONDS))
        if mv.running:
            try:
                t0 = time.perf_counter()
                mv.step()
                mv.last_step_ms = round((time.perf_counter() - t0) * 1000, 1)
                await broadcast()
            except Exception:  # keep the Helicarrier flying; log and continue
                traceback.print_exc()


async def broadcast():
    if not clients:
        return
    msg = {"type": "tick", "tick": mv.tick, "sim_time": S.sim_clock(mv.tick),
           "versions": {u: s.version for u, s in mv.universes.items()}, "step_ms": getattr(mv, "last_step_ms", 0)}
    dead = []
    for ws in clients:
        try:
            await ws.send_json(msg)
        except Exception:
            dead.append(ws)
    for ws in dead:
        clients.discard(ws)


@contextlib.asynccontextmanager
async def lifespan(app):
    global mv
    mv = Multiverse()
    task = asyncio.create_task(ticker())
    yield
    task.cancel()


app = FastAPI(title="S.H.I.E.L.D. Last Sanctuary", lifespan=lifespan)


class IncidentIn(BaseModel):
    event_type: str
    lat: float | None = None
    lon: float | None = None
    severity: float | None = Field(default=None, gt=0, le=1)
    radius_km: float | None = Field(default=None, ge=0.05, le=2)


class ApproveIn(BaseModel):
    universe_id: str | None = None
    what: str = "all"


@app.get("/api/whoami")
async def whoami(role=ANY):
    return {"role": role}


@app.get("/api/config")
async def get_config(role=ANY):
    return {"universes": C.UNIVERSES, "event_types": {k: {"radius_km": v[0], "severity": v[1], "reference": v[2]}
                                                       for k, v in C.EVENT_TYPES.items()},
            "event_needs": C.EVENT_NEEDS, "arsenal": C.ARSENAL, "defense_layers": C.DEFENSE_LAYERS, "drills": attacks.DRILLS, "presets": {k: v[0] for k, v in mv.bigdata.PRESETS.items()},
            "assumptions": {"demand_per_person_day": C.DEMAND_PER_PERSON_DAY,
                            "demand_per_patient_day": C.DEMAND_PER_PATIENT_DAY,
                            "horizon_days": C.PLANNING_HORIZON_DAYS, "evacuate_intensity": C.EVACUATE_INTENSITY,
                            "vulnerable_weight": C.VULNERABLE_WEIGHT, "route_risk_beta": C.ROUTE_RISK_BETA,
                            "minutes_per_tick": C.SIM_MINUTES_PER_TICK}}


@app.get("/api/multiverse")
async def multiverse(role=ANY):
    return S.multiverse_summary(mv)


@app.get("/api/u/{uid}/static")
async def static(uid: str, role=ANY):
    _check(uid)
    return S.static_layers(mv, uid)


@app.get("/api/u/{uid}/state")
async def state(uid: str, role=ANY):
    _check(uid)
    return S.universe_state(mv, uid)


@app.post("/api/u/{uid}/incident")
async def incident(uid: str, body: IncidentIn, role=COMMAND):
    _check(uid)
    if body.event_type not in C.EVENT_TYPES:
        raise HTTPException(400, "unknown event type")
    return mv.trigger_incident(uid, body.event_type, body.lon, body.lat, body.severity, body.radius_km)


@app.post("/api/approve")
async def approve(body: ApproveIn, role=COMMAND):
    if role == "FIELD_COMMANDER" and body.what != "evacuation":
        raise HTTPException(403, "Captain America can approve evacuations; supplies, heroes and portals need Director Fury")
    if body.universe_id:
        _check(body.universe_id)
    return mv.approve(body.universe_id, body.what, approver=role)


@app.post("/api/heroes/dispatch")
async def dispatch(universe_id: str, hero_id: str, incident_id: str, hero_universe: str | None = None, role=DIRECTOR):
    _check(universe_id)
    ok = mv.dispatch_hero(universe_id, hero_id, incident_id, hero_universe)
    if not ok:
        raise HTTPException(409, "hero unavailable, already assigned, or incident not active")
    return {"ok": True}


@app.post("/api/sim/{action}")
async def sim(action: str, role=DIRECTOR):
    if action == "pause":
        mv.running = False
    elif action == "resume":
        mv.running = True
    elif action == "step":
        mv.step()
    elif action == "skip":  # one sim hour, e.g. to show day turning to night
        for _ in range(12):
            mv.step()
    elif action == "slow":  # slow motion: watch Zero Hour vehicles move (5 sim-min every 3 s)
        mv.tick_seconds = C.TICK_SECONDS * 3
    elif action == "normal":
        mv.tick_seconds = C.TICK_SECONDS
    elif action == "auto_on":
        mv.auto = True
    elif action == "auto_off":
        mv.auto = False
    elif action == "autoapprove_on":
        mv.auto_approve = True
    elif action == "autoapprove_off":
        mv.auto_approve = False
    elif action == "reset":
        mv.reset()
    elif action == "scenario":
        mv.start_scenario()
    else:
        raise HTTPException(400, "unknown action")
    return {"ok": True, "running": mv.running, "auto": mv.auto, "auto_approve": mv.auto_approve,
            "tick_seconds": getattr(mv, "tick_seconds", C.TICK_SECONDS)}


@app.post("/api/redteam/{kind}")
async def redteam(kind: str, universe_id: str = "EARTH-1610", role=DIRECTOR):
    if kind not in attacks.DRILLS:
        raise HTTPException(400, "unknown drill")
    _check(universe_id)
    return attacks.run(mv, kind, universe_id)


class AttackIn(BaseModel):
    universe_id: str
    key: str
    x: float | None = None   # local scene metres from the city anchor
    y: float | None = None
    hero_id: str | None = None


class ZeroHourIn(BaseModel):
    universe_id: str
    facility_id: str | None = None
    people: int | None = None
    healthy: int | None = None
    cars: int | None = None
    car_seats: int | None = None
    ambulances: int | None = None
    stretchers: int | None = None
    nearest_hospital_beds: int | None = None
    stranded: bool | None = None


class DefenseIn(BaseModel):
    layer: str
    on: bool


@app.get("/api/u/{uid}/scene")
async def scene(uid: str, role=ANY):
    _check(uid)
    return S.scene(mv, uid)


@app.post("/api/zerohour")
async def zero_hour(body: ZeroHourIn, role=COMMAND):
    """ZERO HOUR: collapse a primary sanctuary and run the priority relocation in parallel."""
    _check(body.universe_id)
    inp = body.model_dump(exclude={"universe_id", "facility_id"})
    res = mv.start_zero_hour(body.universe_id, body.facility_id, inp)
    if not res.get("ok"):
        raise HTTPException(409, res.get("error", "Zero Hour failed"))
    return res


@app.post("/api/zerohour/stop")
async def zero_hour_stop(body: dict, role=COMMAND):
    uid = body.get("universe_id", "")
    _check(uid)
    mv.stop_zero_hour(uid)
    return {"ok": True}


@app.post("/api/attack")
async def attack(body: AttackIn, role=DIRECTOR):
    """ATTACK MODE: the exercise controller plays the villains (physical and cyber)."""
    _check(body.universe_id)
    if body.key not in C.ARSENAL:
        raise HTTPException(400, "unknown attack")
    x = y = None
    if body.x is not None and body.y is not None:
        x, y = body.x + C.ANCHOR_E, body.y + C.ANCHOR_N
        if not mv.universes[body.universe_id].in_bounds(x, y):
            raise HTTPException(400, "target outside the city")
    return mv.launch(body.universe_id, body.key, x, y, body.hero_id)


@app.post("/api/defenses")
async def defenses(body: DefenseIn, role=DIRECTOR):
    if body.layer not in C.DEFENSE_LAYERS:
        raise HTTPException(400, "unknown defence layer")
    mv.gate.defenses[body.layer] = body.on
    mv.log("CYBER", f"Defence '{C.DEFENSE_LAYERS[body.layer]}' switched {'ON' if body.on else 'OFF'} (attack-mode what-if)")
    return mv.gate.defenses


@app.get("/api/u/{uid}/escape")
async def escape(uid: str, x: float, y: float, role=ANY):
    """Best escape route from any point to the best SAFE shelter: recommended vs fastest."""
    from .ops.evacuation import safe_shelters
    from .routing.router import compare, costs_from
    _check(uid)
    us = mv.universes[uid]
    import math
    px, py = x + C.ANCHOR_E, y + C.ANCHOR_N
    rooms = safe_shelters(us)
    # Inside a blast zone the nearest junction is often cut off: people first walk to the nearest
    # junction that still has an open road out, then drive the threat-aware route from there.
    near = sorted(us.node_xy, key=lambda n: math.hypot(us.node_xy[n][0] - px, us.node_xy[n][1] - py))[:60]
    node, options, walk = None, [], 0.0
    for n in near:
        dist = costs_from(us, n)
        options = sorted((dist[us.facilities[f]["node_id"]], f) for f in rooms if us.facilities[f]["node_id"] in dist)
        if options:
            node, walk = n, math.hypot(us.node_xy[n][0] - px, us.node_xy[n][1] - py)
            break
    if not options:
        return {"ok": False, "why": "No safe shelter with free space is reachable from here. Portal evacuation needed."}
    fid = options[0][1]
    c = compare(us, node, us.facilities[fid]["node_id"])
    pack = lambda r: {"travel_min": r["travel_min"], "max_risk": r["max_risk"], "xy": S._lx(us, r["nodes"])}
    return {"ok": True, "shelter": fid, "shelter_name": us.facilities[fid]["facility_name"], "free": rooms[fid],
            "recommended": pack(c["recommended"]), "fastest": pack(c["fastest"]) if c["fastest"] else None,
            "same": c["same"], "why": c["why"], "alternatives": len(options), "walk_m": round(walk),
            "start": S.L(*us.node_xy[node])}


@app.post("/api/ingest")
async def ingest(env: dict):
    """Public ingestion endpoint for external feeds. No token: the HMAC envelope IS the credential."""
    res = mv.gate.submit(env)
    if res["outcome"] == "ACCEPTED" and env.get("kind") == "INCIDENT":
        p = env["payload"]
        mv._accept(mv.universes[p["universe_id"]], p, res["x"], res["y"], res.get("evidence"))
    return {k: v for k, v in res.items() if k not in ("x", "y")}


@app.get("/api/security")
async def security(role=ANY):
    return S.security_view(mv)


@app.get("/api/analytics/{uid}")
async def analytics(uid: str, role=ANY):
    _check(uid)
    return {"stats": mv.bigdata.stats(), "hotspots": mv.bigdata.hotspots.get(uid, []),
            "depletion": mv.bigdata.depletion(uid, 15),
            "queries": {k: mv.bigdata.run_preset(k, uid) for k in mv.bigdata.PRESETS}}


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    await websocket.accept()
    clients.add(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        clients.discard(websocket)


def _check(uid):
    if uid not in mv.universes:
        raise HTTPException(404, "unknown universe")


@app.get("/")
async def index():
    return FileResponse(C.FRONTEND_DIR / "index.html")


app.mount("/", StaticFiles(directory=C.FRONTEND_DIR), name="static")
