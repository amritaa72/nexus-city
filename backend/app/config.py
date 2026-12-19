"""Central configuration for the S.H.I.E.L.D. Last Sanctuary command system.

Every number here is a SIMULATION ASSUMPTION, not an official emergency
standard or official Marvel statistic. They are kept in one place so the
demo can explain and change them.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
GENERATED_DIR = DATA_DIR / "generated"
HISTORY_DIR = DATA_DIR / "history"
FRONTEND_DIR = ROOT.parent / "frontend"

RANDOM_SEED = 42

# ---------------------------------------------------------------------------
# Geography. Cities are built in a projected metric CRS (UTM 18N, the zone
# that covers New York) so buffers and distances are in real metres, then
# exported to WGS84 lon/lat for GeoJSON and the map.
# ---------------------------------------------------------------------------
METRIC_CRS = "EPSG:32618"
GEO_CRS = "EPSG:4326"
ANCHOR_E = 584_000.0  # south-west corner of the simulation box, roughly Brooklyn
ANCHOR_N = 4_501_000.0
GRID_N = 21            # street intersections per side
GRID_SPACING_M = 180.0 # block size -> ~3.6 km city
RIVER_ROW = 12         # river runs between intersection rows 12 and 13
BRIDGE_COLS = (4, 10, 16)
CELL_N = 16            # population grid squares per side (split by district borders)

# ---------------------------------------------------------------------------
# The multiverse. Each universe has its own "variant" of Nexus City (a nod to
# Loki's TVA: every timeline has variants). Stock multipliers make some
# universes rich and some starving, so fairness BETWEEN universes matters.
# Earth numbers are Marvel's real designations; the cities are original.
# ---------------------------------------------------------------------------
UNIVERSES = [
    {
        "id": "EARTH-1610", "name": "Nexus City (Earth-1610)",
        "tagline": "Miles Morales' Earth - the Ultimate universe",
        "seed": 42, "stock": 0.85, "pop_scale": 1.05, "color": "#ff2e63",
    },
    {
        "id": "EARTH-199999", "name": "Nexus City (Earth-199999)",
        "tagline": "The MCU's Earth - home of the Avengers Compound",
        "seed": 7, "stock": 1.7, "pop_scale": 0.95, "color": "#2ec4ff",
    },
    {
        "id": "EARTH-838", "name": "Nexus City (Earth-838)",
        "tagline": "The Illuminati's Earth (Multiverse of Madness)",
        "seed": 838, "stock": 1.25, "pop_scale": 0.9, "color": "#ffd23f",
    },
    {
        "id": "EARTH-65", "name": "Nexus City (Earth-65)",
        "tagline": "Gwen Stacy's Earth - already running dry",
        "seed": 65, "stock": 0.45, "pop_scale": 1.0, "color": "#c77dff",
    },
]
UNIVERSE_IDS = [u["id"] for u in UNIVERSES]

DISTRICTS = [
    # id, name, people per km2, vulnerable share range, (seed x, seed y) in grid units
    ("D01", "Brooklyn Heights", 14000, (0.22, 0.32), (4.0, 16.5)),
    ("D02", "Central Nexus", 10000, (0.12, 0.18), (11.0, 16.0)),
    ("D03", "Ironworks", 3000, (0.10, 0.16), (17.0, 17.0)),
    ("D04", "Harbor Point", 6000, (0.18, 0.26), (10.0, 11.0)),
    ("D05", "Midtown Medical", 7500, (0.25, 0.35), (4.5, 5.0)),
    ("D06", "Greenhaven", 9000, (0.20, 0.30), (15.5, 4.5)),
]

# Facilities per district: (hospitals, shelters, warehouses, medical centres)
FACILITY_PLAN = {
    "D01": (2, 3, 2, 0), "D02": (1, 2, 1, 0), "D03": (1, 1, 4, 0),
    "D04": (1, 2, 2, 0), "D05": (4, 1, 1, 2), "D06": (1, 6, 2, 0),
}

RESOURCE_UNITS = {
    "FOOD": "ration_packs", "WATER": "litres", "MEDICAL_KITS": "kits",
    "MEDICINES": "doses", "POWER_UNITS": "arc_cells", "RESCUE_EQUIPMENT": "kits",
}

# Demand per sheltered person per day (prototype assumption, configurable).
DEMAND_PER_PERSON_DAY = {"WATER": 3.0, "FOOD": 2.0, "MEDICAL_KITS": 0.1, "MEDICINES": 0.3}
# Hospital patients need more medical supply.
DEMAND_PER_PATIENT_DAY = {"WATER": 6.0, "FOOD": 2.0, "MEDICAL_KITS": 1.0, "MEDICINES": 4.0}
PLANNING_HORIZON_DAYS = 3.0
CASUALTY_RATE = 0.03        # share of exposed people needing a hospital, scaled by severity
EVACUATE_INTENSITY = 0.30   # cells above this hazard intensity must be evacuated
VULNERABLE_WEIGHT = 2.0     # extra priority for vulnerable residents

# Route cost: risk-inflated travel time, dimensionless: tt/TT_REF * (1 + BETA*risk)
ROUTE_RISK_BETA = 4.0
DAMAGED_SPEED_FACTOR = 0.4

# Simulation clock
TICK_SECONDS = float(os.environ.get("NEXUS_TICK_SECONDS", "1.0"))
SIM_MINUTES_PER_TICK = 5
AUTO_EVENT_PROB = 0.06      # per universe per tick in auto mode

EVENT_TYPES = {
    # type: (default radius km, default severity, MCU/comic reference)
    "DIMENSIONAL_BREACH": (0.55, 0.85, "A tear between realities, like the incursions in Doctor Strange in the Multiverse of Madness"),
    "ALIEN_INVASION": (0.7, 0.8, "A Chitauri-style assault, like the Battle of New York (The Avengers, 2012)"),
    "INFRASTRUCTURE_COLLAPSE": (0.25, 0.9, "Buildings and bridges failing, the kind of mess Damage Control cleans up"),
    "ENERGY_DISRUPTION": (0.8, 0.6, "A grid failure, as when Ultron hijacked the world's networks"),
    "PORTAL_FAILURE": (0.35, 0.7, "A Sling Ring portal collapsing mid-transfer"),
}

# Which hero capabilities each event calls for.
EVENT_NEEDS = {
    "DIMENSIONAL_BREACH": ["DIMENSIONAL", "COMBAT", "URBAN_RESCUE"],
    "ALIEN_INVASION": ["COMBAT", "AERIAL", "CROWD_CONTROL"],
    "INFRASTRUCTURE_COLLAPSE": ["HEAVY_RESCUE", "URBAN_RESCUE"],
    "ENERGY_DISRUPTION": ["POWER_RESTORE", "AERIAL"],
    "PORTAL_FAILURE": ["DIMENSIONAL"],
}

# ---------------------------------------------------------------------------
# Security. Dev defaults are deterministic so the demo is repeatable; set the
# env vars in any real deployment.
# ---------------------------------------------------------------------------
MASTER_SECRET = os.environ.get("NEXUS_MASTER_SECRET", "dev-only-shield-master-secret-change-me")
AUDIT_SECRET = os.environ.get("NEXUS_AUDIT_SECRET", "dev-only-audit-ledger-secret")
MAX_CLOCK_SKEW_S = 120
RATE_LIMIT_PER_S = 4.0
RATE_LIMIT_BURST = 8
CORROBORATION_TICKS = 3     # how long a signed-but-unconfirmed report may wait for sensor evidence
INVENTORY_SIGMA_LIMIT = 6.0
SUSPEND_TICKS = 12          # circuit-breaker suspension of a flooding source

ROLE_TOKENS = {
    os.environ.get("NEXUS_TOKEN_DIRECTOR", "fury-director-token"): "DIRECTOR",   # Nick Fury
    os.environ.get("NEXUS_TOKEN_FIELD", "cap-field-token"): "FIELD_COMMANDER",  # Captain America
    os.environ.get("NEXUS_TOKEN_ANALYST", "agent-analyst-token"): "ANALYST",   # S.H.I.E.L.D. analyst, read-only
}

TRAPPED_RATE = 0.01  # share of exposed people trapped (needs a rescue-capable hero), scaled by severity

# ---------------------------------------------------------------------------
# Villain arsenal for ATTACK MODE. Physical attacks and cyber attacks live in
# one arsenal because in this crisis both hit the same mission.
# ---------------------------------------------------------------------------
ARSENAL = {
    # physical
    "KINGPIN_COLLIDER": {"kind": "PHYSICAL", "event_type": "DIMENSIONAL_BREACH", "villain": "Kingpin",
                         "desc": "Kingpin's super-collider tears a hole between universes (Spider-Man: Into the Spider-Verse)."},
    "SPOT_PORTAL_COLLAPSE": {"kind": "PHYSICAL", "event_type": "PORTAL_FAILURE", "villain": "The Spot",
                             "desc": "The Spot's holes make a portal implode (Spider-Man: Across the Spider-Verse)."},
    "CHITAURI_INVASION": {"kind": "PHYSICAL", "event_type": "ALIEN_INVASION", "villain": "Loki's Chitauri",
                          "desc": "The Chitauri army pours through the sky, like the Battle of New York (The Avengers)."},
    "RHINO_RAMPAGE": {"kind": "PHYSICAL", "event_type": "INFRASTRUCTURE_COLLAPSE", "villain": "Rhino",
                      "desc": "Rhino smashes through bridges and buildings."},
    "ELECTRO_BLACKOUT": {"kind": "PHYSICAL", "event_type": "ENERGY_DISRUPTION", "villain": "Electro",
                         "desc": "Electro drains the power grid."},
    # cyber
    "SKRULL_FORGERY": {"kind": "CYBER", "drill": "skrull_forgery", "villain": "Skrull agent",
                       "desc": "A shapeshifter impersonates S.H.I.E.L.D. Field Ops with a forged signature."},
    "SKRULL_INFILTRATOR": {"kind": "CYBER", "drill": "skrull_stolen_key", "villain": "Skrull infiltrator",
                           "desc": "A Skrull with a STOLEN sensor key reports a breach that never happened, to trigger a pointless evacuation."},
    "HYDRA_STOCK": {"kind": "CYBER", "drill": "hydra_inventory", "villain": "HYDRA sleeper",
                    "desc": "A HYDRA insider inflates a warehouse's stock 12x so Fury plans around supplies that don't exist."},
    "HYDRA_BEDS": {"kind": "CYBER", "drill": "hydra_beds", "villain": "HYDRA sleeper",
                   "desc": "HYDRA sets a hospital to 10x its real beds so casualties get sent to a full hospital."},
    "HYDRA_LEDGER": {"kind": "CYBER", "drill": "hydra_ledger", "villain": "HYDRA (Project Insight)",
                     "desc": "An insider rewrites the audit log to hide earlier attacks."},
    "ULTRON_FLOOD": {"kind": "CYBER", "drill": "ultron_flood", "villain": "Ultron",
                     "desc": "Ultron's botnet floods the gateway with 300 messages."},
    "MYSTERIO_SPOOF": {"kind": "CYBER", "drill": "location_spoof", "villain": "Mysterio",
                       "desc": "Mysterio's illusion tech fakes a hero's GPS position."},
    "MYSTERIO_REPLAY": {"kind": "CYBER", "drill": "replay", "villain": "Mysterio",
                        "desc": "Mysterio replays a captured genuine alert to cause a second, fake emergency."},
    "VULTURE_HEIST": {"kind": "CYBER", "drill": "portal_tamper", "villain": "Vulture",
                      "desc": "Vulture intercepts a portal supply manifest and redirects it (he robbed Damage Control in Homecoming)."},
}
DEFENSE_LAYERS = {
    "signature": "HMAC signature check (stops forgers)",
    "replay": "Nonce / duplicate-ID replay protection",
    "rate_limit": "Rate limit + circuit breaker (stops floods)",
    "corroboration": "Sensor corroboration (stops signed lies)",
    "plausibility": "Statistical + physical plausibility (stops stock and bed tampering)",
}
