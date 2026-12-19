# Nexus City: architecture

One Python server simulates four universes, protects their data and plans the response. One browser page shows it as a 3D Spider-Verse city. They talk over HTTP (commands) and a WebSocket (a "tick happened, refresh" signal once per sim step).

```mermaid
flowchart LR
  subgraph Browser["Browser (frontend/ — plain JS, no build step)"]
    UI["main.js<br/>modes: Attack / Mission / Zero Hour<br/>panels, inspector, targeting"]
    C3D["city3d.js<br/>three.js 3D city, effects,<br/>vehicles, day/night"]
    MM["minimap.js<br/>Leaflet GTA-style map"]
  end

  subgraph Server["Python server (backend/app/) — FastAPI"]
    API["main.py<br/>REST API + WebSocket + ticker<br/>role tokens (Fury / Cap / Agent)"]
    ENG["sim/engine.py<br/>Multiverse: the single source of truth<br/>step(), incidents, approvals"]
    ZH["sim/zerohour_ops.py + ops/zerohour.py<br/>Zero Hour: triage, beds, vehicle trips"]
    subgraph Cyber["Cybersecurity (security/)"]
      GATE["gate.py: 9-step check on every report"]
      CRY["crypto.py: HMAC-SHA256 signatures"]
      LED["ledger.py: hash-chained audit log"]
    end
    subgraph Data["Big Data (analytics/)"]
      BD["bigdata.py<br/>DuckDB + Parquet, z-scores,<br/>DBSCAN hotspots, EWMA forecasts"]
    end
    subgraph Plan["Planning (gis/, routing/, ops/)"]
      GIS["gis/spatial.py: danger zones, damage"]
      RT["routing/router.py: safest route (Dijkstra)"]
      EV["ops/evacuation.py: Captain America"]
      AL["ops/allocation.py: Nick Fury, fair shares"]
      MV["ops/multiverse.py: Doctor Strange portals"]
      HE["ops/heroes.py: hero dispatch"]
    end
    ATK["sim/attacks.py<br/>villain arsenal (physical + cyber)"]
  end

  subgraph Disk["Data (backend/data/)"]
    GEN["generated/: 4 cities<br/>roads, blocks, facilities (GeoJSON/CSV)"]
    HIST["history/: 3.7M sensor rows (Parquet)"]
  end

  UI -- "HTTP: attack, approve,<br/>zero hour, state" --> API
  API -- "WebSocket tick" --> UI
  UI --> C3D & MM
  API --> ENG
  ATK --> GATE
  ENG --> GATE --> CRY
  GATE --> LED
  GATE -- "needs sensor proof" --> BD
  ENG --> GIS --> RT
  ENG --> EV & AL & MV & HE
  ENG --> ZH --> RT
  ZH --> CRY
  BD --> HIST
  ENG --> GEN
```

## One tick, step by step (every second; 5 simulated minutes)

1. **Sense (Big Data).** Every city block has a sensor. Each tick writes about 1,200 readings into DuckDB. Each reading is compared with a 7-day, hour-of-day baseline built from 3.7M historical rows. Readings far from normal (z-score > 4) are clustered with DBSCAN into hotspots.
2. **Verify (Cybersecurity).** Every incoming report passes `security/gate.py`: schema, rate limit, known source, HMAC signature, clock, replay (nonce), role, value bounds, and plausibility. A signed report still needs sensors to agree, so a stolen key can't fake a disaster. Every accepted change goes into a hash-chained ledger that shows if anyone rewrites history.
3. **Assess (GIS).** An accepted incident becomes a real danger zone in metres. It marks blocks SAFE, CAUTION or UNSAFE, damages roads and takes facilities offline.
4. **Plan (Operations).**
   - **Evacuation:** worst hazard first, vulnerable people count double. Each group goes to the nearest safe shelter with room, by the safest route.
   - **Supplies:** weighted max-min fairness. The worst-off is raised first, and fairness is measured with Jain's index.
   - **Multiverse:** rich universes share their surplus, and people who can't be sheltered at home cross through portals.
   - **Heroes:** heroes are matched to incidents by capability, speed and availability.
5. **Act.** Nick Fury (or the autopilot) approves the plan. Convoys, supply trucks and heroes then move tick by tick. If a road breaks, only the affected movements are rerouted.
6. **Show.** The server sends a WebSocket signal. The page fetches the new state and redraws the city, minimap and panels.

## The three modes

| Mode | Who you are | What it exercises |
|---|---|---|
| Attack | the villains | `sim/attacks.py` sends physical incidents and cyber attacks through the same gate. Shield switches turn defences off to show the damage. |
| Mission | S.H.I.E.L.D. | The full loop above: routes, heroes, analytics, cyber dashboard. |
| Zero Hour | crisis cell | A primary sanctuary collapses. Triage (RED/YELLOW/GREEN), hospital beds by priority, car and ambulance trips with signed driver orders, and a before-vs-after comparison. It runs in parallel and books its beds first. |

## Folder map

```
backend/
  app/
    main.py          web server, API, WebSocket, roles
    config.py        every assumption in one place (rates, thresholds, villains)
    world/           city generator + in-memory state per universe
    gis/  routing/   danger zones, damage, safest routes
    ops/             evacuation, allocation, multiverse relief, heroes, zero hour
    analytics/       Big Data: DuckDB, baselines, anomalies, hotspots, forecasts
    security/        signatures, the 9-step gate, audit ledger
    sim/             engine (tick loop), attacks, story mode, zero hour runner
    serialize.py     turns state into JSON for the page
  scripts/           generate_world.py (data), validate_dataset.py (13k checks)
  tests/             20 pytest tests
frontend/
  index.html  style.css
  js/main.js  js/city3d.js  js/minimap.js
  vendor/     three.js + Leaflet (bundled, works offline)
docs/            this file, plan_fixes.md
```

## Design choices that matter

- **One source of truth.** The `Multiverse` object owns all state, and every request handler is `async`. Everything runs on one event loop, so there are no data races.
- **Ground truth is kept apart from reports.** The simulator knows what really happened, while S.H.I.E.L.D. only sees verified reports. That separation is what lets the demo prove that cyber defences matter.
- **Capacity is a hard limit.** Shelters, beds and portals are never overfilled. Anything left over is reported as unmet need.
- **Deterministic data.** The world is generated from fixed seeds, so every demo run starts identically.
