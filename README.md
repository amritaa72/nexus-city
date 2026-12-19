# S.H.I.E.L.D. // Avengers Protocol: The Last Sanctuary

A working prototype for **Problem Statement 02: The Last Sanctuary** (Operation Doomsday, RVCE Accelerate).
As the multiverse collapses, Nick Fury's S.H.I.E.L.D. finds safe zones, Captain America evacuates civilians, and
limited food, water and medicine are shared **efficiently and fairly**, inside each city and **between universes**.

The two registered domains are built into the engine itself, not added as extra dashboard panels:

| Domain | What actually runs |
|---|---|
| **Big Data / Analytics** | 1,199 sensors stream 5 metrics per tick into **DuckDB**. A **3.74 M-row Parquet history** (7 days) gives every sensor an hour-of-day baseline. Live z-scores feed **DBSCAN** hotspot detection, which finds affected people from sensor data. **EWMA burn-rate forecasting** shows when stocks run out. **Weighted max-min (water-filling) allocation** is scored with **Jain's fairness index**. |
| **Cybersecurity** | Every report, stock update, GPS fix and portal manifest passes a **9-step gate**: schema, token-bucket rate limit and circuit breaker, source registry, **HMAC-SHA256** with per-source derived keys, clock-skew window, **nonce replay** and duplicate-ID checks, authorisation, coordinate bounds, and **plausibility from the Big Data layer**. Failures are **quarantined** and never applied. An **HMAC hash-chained audit ledger** is tamper-evident. **RBAC**: Fury, Cap and an analyst have different clearances. **9 red-team drills** attack the real gate. |

The two domains depend on each other. A report with a valid signature is still checked against live sensor
evidence, because a stolen key can sign a lie. An inventory update is checked against the change sizes seen in
the 7-day history, so stock inflation is caught even when the signature is real.

---

## Run it

```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python scripts/generate_world.py      # ~10 s: 4 cities + 3.74M-row Parquet history (seed 42)
python scripts/validate_dataset.py    # 13,186 checks
python -m pytest -q                   # 20 tests incl. the full scenario and Zero Hour
uvicorn app.main:app --port 8000
```
Open **http://localhost:8000** (Chrome or Edge with WebGL) and press **▶ Story mode**.
No internet is needed except for Google Fonts, which falls back to system fonts. three.js and Leaflet are vendored.

## v2: the Spider-Verse command experience

**Two modes** (top-left):

| Mode | You are | What you do |
|---|---|---|
| 🦹 **Attack mode** | the villains | *Villain arsenal*: 5 physical attacks (Kingpin's collider, The Spot's portal collapse, Loki's Chitauri, Rhino, Electro blackout) and 9 **cyber** attacks (Skrull forgery and infiltrator, HYDRA stock/beds/ledger tampering, Ultron flood, Mysterio spoof and replay, Vulture's key heist). Arm one, then click a block in the city. *S.H.I.E.L.D. shields*: switch off a defence (signature, replay, rate limit, sensor corroboration, plausibility) and fire again to see the real damage: fake evacuations, phantom stock, trucks arriving short. *Attack results*: accepted vs quarantined vs rejected, with the reason. |
| 🛡️ **Mission mode** | S.H.I.E.L.D. | *How we solve it*: the 8-step loop with live numbers. *Cap + routes*: click an evacuation to see the **recommended route (green)** vs the **fastest route (red)** and why. *Avengers*: dispatch heroes and ride along in **Hero POV** (missions solved, civilians rescued, log). Cyber, data and Fury's approval tabs. |

**City**: each universe is its own 3D Nexus City in its own art style (Earth-1610 Miles Morales Ultimate, MCU, Illuminati 838, Gwen-verse 65), with halftone shading, comic outlines and SFX lettering. Switching universe plays a dimensional jump. Time runs on a 24h clock (⏩ 1h skips ahead) with a day-to-night transition and lit windows that black out when Electro hits.

**Click anything**: a block shows its district's attacks, trapped people and a **best escape route from here**. A shelter, hospital or depot opens its stock and a 👁 **street view from that spot**. The circular **GTA-style minimap** (bottom-left) shows safe/unsafe blocks, blocked roads, convoys and heroes, with your camera arrow.

## Crisis round: Zero Hour (collapse of a primary sanctuary)

Press **⚡ ZERO HOUR** (top-left). Pick the sanctuary that collapses (the busiest shelter is preselected, or click any ⛺ in the city), enter your crisis inputs and press **Trigger Zero Hour**. Defaults follow our scenario: 100 people inside, 23 healthy, 4 cars with 4 seats each, 4 ambulances with 2 stretchers each, and only 23 free beds at the nearest hospital.

| Brief requirement | What happens | Where to look |
|---|---|---|
| Mark the compromised zone unsafe | The collapse goes through the same signed, sensor-checked incident pipeline. The sanctuary goes OFFLINE, its capacity and stock are lost, nearby roads are blocked, and the crisis area **glows green** in the 3D city and the minimap. | City, minimap |
| Redirect the affected population | **START triage**: RED (e.g. severe head injury) goes to the nearest full hospital, alone in an ambulance; YELLOW goes to a hospital or medical centre; GREEN is re-sheltered by car. Beds are given out by priority, not arrival order. When the nearest hospital's 23 beds are full, the rest go to the next nearest by road time. | *Triage* |
| Transport and communication | Vehicles run real trips: load at the triage point, drive the safest open route, unload, return for the next group. 4 cars × 4 seats − 4 drivers = 12 passengers per wave. Cars with spare seats collect stranded civilians on the way. Each driver gets a plain-language order, **HMAC-signed** and written to the tamper-evident ledger. | *Fleet + orders*, moving 🚑/🚗 in the city |
| Re-prioritise resources | Buildings that take in Zero Hour people get an overcrowding boost in the fair allocator, so supplies follow the people. Occupancy bars flag overcrowding risk. | *Beds + supplies* |
| Respect constraints and report unmet need | Nobody is placed over a bed or place limit. Anyone left over is listed as UNMET, never hidden. | *Triage*, *Beds + supplies* |
| Compare original vs revised plan | Shows what breaks if the original plan is kept (people and supplies sent to a ruin, routes over blocked roads, lost stock), safety and capacity before vs after, triage vs first-come-first-served, and "everyone to the nearest hospital" (54 patients over capacity). | *Before vs after* |
| Runs in parallel | Zero Hour books its beds and places first. Normal evacuation, supplies and attacks keep running on what is left. If a new attack hits a Zero Hour hospital or road, every trip that has not left yet is re-planned automatically. | Fire an attack in Attack mode during Zero Hour |

🐢 **Slow motion** (Zero Hour tab) runs 5 sim-minutes every 3 seconds, so you can watch the vehicles. Code: `backend/app/ops/zerohour.py`, `backend/app/sim/zerohour_ops.py`. Tests: `backend/tests/test_zerohour.py`.

## The 3-minute demo script (one story, every objective)

| Tick | What happens | What to point at | Objective |
|---|---|---|---|
| 2 | **Dimensional breach** over Brooklyn Heights, Earth-1610 | Danger zone is a metric buffer intersected with population cells, roads and facilities. Red = UNSAFE, yellow = CAUTION. *Incidents* tab: exposed and vulnerable counts, plus the sensor evidence that confirmed it. | Identify safe and unsafe regions; locate populations |
| 3+ | Cap's evacuation plan is approved | Blue animated convoys. *Cap Evac* tab: triage queue (worst hazard first, vulnerable people count double), nearest **safe** shelter by threat-aware road time. | Evacuation priorities and routes |
| 7 | **Rogers Bridge collapses** under an active convoy | Red blocked road. The feed logs each reroute with old and new travel time. Only the convoys whose roads broke are re-planned. | Respond to changing conditions |
| 10 | **HYDRA** uses a *stolen* gateway key to inflate warehouse water 12x | *Cyber Div.*: QUARANTINED, because the change is far outside the 7-day history and above storage capacity. The allocator never sees the fake stock. | Cyber protects allocation |
| 12 | **Skrull** files a *validly signed* fake breach | Quarantined: no sensor sees anything there. Rejected after 3 ticks. No evacuation is triggered. | Cyber + Big Data together |
| 16 | **Chitauri invasion** in Ironworks; Earth-65 grid fails plus a breach | Competing demand. Shortages are reported honestly (Worst coverage, Jain index). Shelters fill up, so **refugees cross Sling Ring portals** to quiet universes. Rich universes send supplies above their own safety reserve. | Efficient and fair distribution among universes |
| any | **Avengers** dispatched | Hulk/Thor clear blocked roads and convoys reroute. Iron Man restores power. Doctor Strange contains breaches, even across universes. No hero is double-assigned. | Heroes support the system |
| 24 | **Ultron botnet** sends 300 messages | Rate limits, unknown sources and duplicate detection reject all 300. The circuit breaker suspends the hijacked gateway and genuine reports fail over to the Field Ops channel. | Resilience |

Then try it live: switch **role** to *Agent (analyst)* and press Approve to show the 403. Press **HYDRA audit-log rewrite**
to see the ledger flip to *TAMPERED at entry N*. You can also arm a threat and click anywhere on the map.

## How the system answers the mission objectives

| Objective | Implementation | Code |
|---|---|---|
| Identify and monitor safe and unsafe regions | Hazard field from accepted incidents (metric buffers, intensity fading to the edge). Cells are SAFE, CAUTION or UNSAFE. Each universe gets a stability index. | `gis/spatial.py`, `sim/engine.py:stability` |
| Locate affected populations | Two independent ways: (1) zone ∩ population-cell intersection with area-weighted counts, (2) **sensor anomaly clustering (DBSCAN)**, which finds people from data alone | `gis/spatial.py:assess`, `analytics/bigdata.py:detect_hotspots` |
| Evacuation priorities and routes | Priority = hazard × (1 + 2 × vulnerable share). Dijkstra on the road graph with cost = time × (1 + 4 × risk). Blocked roads are **removed**, not just made expensive. Shelter capacity is respected. Casualties go to hospital beds. | `ops/evacuation.py`, `routing/router.py` |
| Monitor resources | Per-facility inventory with units, reservations, consumption per tick, EWMA depletion forecast | `analytics/bigdata.py:depletion` |
| Efficient and fair distribution | Per resource: net demand, then **weighted max-min fair split**, then cheapest reachable depot. Constraints Σⱼx ≤ supply and Σᵢx ≤ demand hold by construction. Unmet demand and **Jain's index** are reported. **Between universes**: donors keep 1.5x their own need plus a reserve for 5% of their population; the rest is shared by the same fair rule through capacity-limited portals. People who cannot be sheltered at home are evacuated to another universe. | `ops/allocation.py`, `ops/multiverse.py` |
| Respond to changing conditions | Event-driven world state. Accepted events mutate roads, facilities and cells. Only the plans are recomputed; committed movements on broken roads are rerouted or reported as stalled. | `sim/engine.py` |

## Avengers cheat-sheet (who does what here)

| Character | Who they are | Role in this system |
|---|---|---|
| **Nick Fury** | Director of S.H.I.E.L.D., the spy agency that assembled the Avengers | Command operator. Approves supply runs, hero dispatch and portal transfers. |
| **Captain America** (Steve Rogers) | WWII super-soldier and the Avengers' field leader | Evacuation commander. Can approve evacuations only (RBAC). |
| **Maria Hill** | Fury's deputy at S.H.I.E.L.D. | Face of the Cyber Division tab |
| **F.R.I.D.A.Y.** | Tony Stark's AI assistant (it replaced J.A.R.V.I.S.) | The Big Data / analytics engine |
| **Doctor Strange** | Sorcerer who opens portals with a **Sling Ring** | Portals between universes; can respond across realities |
| **HYDRA** | Secret organisation that infiltrated S.H.I.E.L.D. from within (*Captain America: The Winter Soldier*) | Insider-threat drills: stolen keys, stock tampering, audit-log rewrite |
| **Skrulls** | Shapeshifting aliens who impersonate people (*Captain Marvel*, *Secret Invasion*) | Impersonation and fake-report drills |
| **Ultron** | Rogue AI that spread through the internet (*Age of Ultron*) | Botnet flood drill |
| **Chitauri** | Alien army from the Battle of New York (*The Avengers*, 2012) | Alien-invasion event type |
| **Damage Control** | Agency that cleans up after superhero battles (*Spider-Man: Homecoming*) | Repairs roads when an incident resolves; depot name |
| **Incursions** | Universes colliding (*Doctor Strange in the Multiverse of Madness*) | Dimensional-breach event type |
| **Earth-1610 / 199999 / 838 / 65** | Real Marvel universe numbers: Ultimate (Miles Morales), MCU, Illuminati world, Spider-Gwen's world | The four universes, each with its own variant of Nexus City |
| Miles Morales, Gwen Stacy, Captain Carter, Maria Rambeau, Black Bolt, Reed Richards | The heroes who belong to those universes | Each universe's local responders |

Hero capability scores are illustrative, not official Marvel data. Nexus City is an original, fully synthetic city.

## Fixes to the original plan's logic gaps

See [`docs/plan_fixes.md`](docs/plan_fixes.md). In short:
1. **One universe does not answer the brief.** The brief asks for fair distribution *among surviving universes*. There are now 4 universes, Sling Ring portals, inter-universe fair relief and refugee evacuation.
2. **"Fair" had no definition or metric.** It now uses weighted max-min fairness, Jain's index and worst-coverage reporting.
3. **Supplies were sent to the danger zone while people were evacuated out of it.** Demand now follows people to shelters and hospitals.
4. **A valid signature does not mean a true report.** Reports also need sensor corroboration: HMAC proves who sent a message, sensors check whether it is true.
5. **The Big Data domain had no real data scale or analytics.** It now has a 3.74M-row history, a live columnar stream, baselines, anomaly detection, clustering and forecasting.
6. **Duplicate reports would create duplicate incidents.** Spatio-temporal de-duplication merges them, and the Ultron flood test proves it.
7. **Concurrency.** All handlers share one event-loop thread with the ticker, so the single world state is never mutated by two threads at once.
8. **Shelters inside a danger zone** were not excluded, **hero effects** were cosmetic, and there was **no donor safety rule**. All three are fixed.

## Layout
```
backend/app/
  config.py            every assumption in one place
  world/generator.py   deterministic city generator (roads with river + 3 bridges, Voronoi districts, cells, facilities)
  world/state.py       the single in-memory world per universe
  gis/spatial.py       buffers, intersections, damage rules, hazard field
  routing/router.py    threat-aware Dijkstra, blocked edges excluded
  ops/evacuation.py    Captain America's triage + shelter assignment
  ops/allocation.py    Nick Fury's fair allocator (water-filling, Jain)
  ops/multiverse.py    inter-universe relief + refugee portals
  ops/heroes.py        Avengers Response Unit scoring
  analytics/bigdata.py F.R.I.D.A.Y.: Parquet history, DuckDB stream, z-scores, DBSCAN, EWMA
  security/            crypto (HMAC), gate (9 checks), ledger (hash chain)
  sim/engine.py        Helicarrier core: tick loop, incidents, approvals, rerouting, scenario
  sim/attacks.py       red-team drills
  main.py              FastAPI REST + WebSocket, RBAC
frontend/              Leaflet command centre (vanilla JS, no build step)
backend/scripts/       generate_world.py, validate_dataset.py
backend/tests/         17 tests incl. end-to-end scenario
```

## Honest limits
* The street network is procedural (a jittered grid with a river and 3 bridges), not OpenStreetMap. The build network blocked OSM, and the organisers allow self-made data. GeoJSON is real lon/lat around Brooklyn, and analysis runs in UTM metres.
* Allocation is a transparent greedy plus fair-split heuristic. It is not proven globally optimal.
* Demand rates, casualty rate, throughput and similar numbers are documented assumptions in `config.py`, not emergency standards.
* The UI holds the dev role tokens so judges can switch roles. Set real tokens via `.env` in any non-demo use, and update the role dropdown in `frontend/index.html` to match.
