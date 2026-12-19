"""F.R.I.D.A.Y. analytics: the Big Data layer.

* A sensor in every population cell of every universe streams 5 metrics
  each tick (dimensional flux, structural strain, grid power, distress calls,
  crowd density): about 1,200 readings per tick into a DuckDB columnar table.
* A 7-day history (~2.4 million sensor rows plus ~1.3 million inventory rows,
  Parquet) gives each sensor an hour-of-day baseline (mean, std) computed
  with SQL aggregation.
* Live readings are scored as z-scores against that baseline. Anomalous
  sensors are clustered with DBSCAN into hotspots: that is how the system
  LOCATES affected populations from data rather than from the incident report.
* The same evidence corroborates incoming incident reports (feeds the
  security gate) and the inventory-delta baseline flags tampering.
* Burn-rate (EWMA) forecasting estimates hours until each stock runs out.
"""
from __future__ import annotations

import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from sklearn.cluster import DBSCAN

from .. import config as C

TICKS_PER_DAY = 24 * 60 // C.SIM_MINUTES_PER_TICK  # 288
HISTORY_DAYS = 7
METRICS = ("flux", "strain", "power", "distress", "crowd")
ANOMALY_Z = 4.0
COMMERCIAL = {"D02", "D03"}


def _diurnal(hour):
    return 0.5 + 0.5 * np.sin((hour - 13) / 24 * 2 * np.pi)  # peaks around 19:00


def baseline_signal(hour: np.ndarray, pop: np.ndarray, commercial: np.ndarray, rng, n_shape):
    """Normal-day behaviour; history and live data come from the same model."""
    h = hour[:, None] if hour.ndim == 1 else hour
    di = _diurnal(h)
    flux = 1.0 + 0.04 * np.sin(h / 24 * 2 * np.pi) + rng.normal(0, 0.06, n_shape)
    strain = 0.2 + 0.03 * di + rng.normal(0, 0.02, n_shape)
    power = 0.5 + 0.25 * di + rng.normal(0, 0.04, n_shape)
    lam = np.maximum(pop / 4000.0 * (0.6 + 0.6 * di), 0.05)
    distress = rng.poisson(lam).astype(np.float32)
    work = np.where(commercial, 1.0 + 0.6 * np.exp(-((h - 13) ** 2) / 18), 1.0 - 0.3 * np.exp(-((h - 13) ** 2) / 18))
    crowd = work + rng.normal(0, 0.05, n_shape)
    return flux, strain, power, distress, crowd


def generate_history(universes: dict, out_dir: Path = C.HISTORY_DIR, seed: int = C.RANDOM_SEED) -> dict:
    """Write 7 days of sensor + inventory history to Parquet. Deterministic."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    T = HISTORY_DAYS * TICKS_PER_DAY
    ticks = np.arange(-T, 0)
    hour = (ticks % TICKS_PER_DAY) * C.SIM_MINUTES_PER_TICK / 60.0
    counts = {}
    for uid, us in universes.items():
        ids = list(us.cells)
        pop = np.array([us.cells[c]["base_population"] for c in ids], dtype=np.float32)
        com = np.array([us.cells[c]["district_id"] in COMMERCIAL for c in ids])
        shape = (T, len(ids))
        sig = baseline_signal(hour, pop[None, :], com[None, :], rng, shape)
        df = pa.table({
            "tick": np.repeat(ticks, len(ids)).astype(np.int32),
            "universe_id": pa.array([uid] * (T * len(ids))).dictionary_encode(),
            "sensor_id": pa.array(np.tile(ids, T)).dictionary_encode(),
            **{m: sig[k].astype(np.float32).ravel() for k, m in enumerate(METRICS)},
        })
        pq.write_table(df, out_dir / f"telemetry_{uid}.parquet", compression="zstd")
        counts[f"telemetry_{uid}"] = df.num_rows
        # inventory: per-tick consumption plus a daily restock
        inv_rows = []
        for fid, f in us.facilities.items():
            for res, inv in f["inventory"].items():
                inv_rows.append((fid, res, inv["available"]))
        n = len(inv_rows)
        stock = np.array([r[2] for r in inv_rows], dtype=np.float64)
        burn = stock * rng.uniform(0.002, 0.006, n)  # share of stock used per tick
        delta = -rng.gamma(4.0, burn / 4.0, (T, n))
        restock = (ticks % TICKS_PER_DAY == 0)[:, None]
        delta = delta + restock * (burn * TICKS_PER_DAY * rng.uniform(0.9, 1.1, (T, n)))
        it = pa.table({
            "tick": np.repeat(ticks, n).astype(np.int32),
            "universe_id": pa.array([uid] * (T * n)).dictionary_encode(),
            "facility_id": pa.array(np.tile([r[0] for r in inv_rows], T)).dictionary_encode(),
            "resource_type": pa.array(np.tile([r[1] for r in inv_rows], T)).dictionary_encode(),
            "delta": delta.astype(np.float32).ravel(),
        })
        pq.write_table(it, out_dir / f"inventory_{uid}.parquet", compression="zstd")
        counts[f"inventory_{uid}"] = it.num_rows
    return counts


class BigData:
    def __init__(self, mv, history_dir: Path = C.HISTORY_DIR):
        self.mv = mv
        self.dir = history_dir
        if not list(history_dir.glob("telemetry_*.parquet")):
            generate_history(mv.universes, history_dir)
        self.con = duckdb.connect(":memory:")
        self.rng = np.random.default_rng(C.RANDOM_SEED + 1)
        self.rows_ingested = 0
        self.history_rows = 0
        self.last_ingest_ms = 0.0
        self._build_baselines()
        self.con.execute("""CREATE TABLE live (tick INTEGER, universe_id VARCHAR, sensor_id VARCHAR,
            district_id VARCHAR, flux REAL, strain REAL, power REAL, distress REAL, crowd REAL, score REAL)""").fetchall()
        self.latest: dict[str, dict] = {}
        self.hotspots: dict[str, list] = {u: [] for u in mv.universes}
        self.burn: dict[tuple, float] = {}

    # ------------------------------------------------------------- baselines
    def _build_baselines(self):
        t0 = time.perf_counter()
        tel = str(self.dir / "telemetry_*.parquet")
        inv = str(self.dir / "inventory_*.parquet")
        self.history_rows = self.con.execute(
            f"SELECT (SELECT count(*) FROM read_parquet('{tel}')) + (SELECT count(*) FROM read_parquet('{inv}'))").fetchall()[0][0]
        agg = ", ".join(f"avg({m}) AS {m}_mu, stddev_samp({m}) AS {m}_sd" for m in METRICS)
        df = self.con.execute(f"""
            SELECT universe_id::VARCHAR AS universe_id, sensor_id::VARCHAR AS sensor_id,
                   CAST(floor(((tick % {TICKS_PER_DAY} + {TICKS_PER_DAY}) % {TICKS_PER_DAY}) / 12) AS INTEGER) AS hour, {agg}
            FROM read_parquet('{tel}') GROUP BY ALL""").df()
        self.base = {}
        for uid, us in self.mv.universes.items():
            ids = list(us.cells)
            d = df[df.universe_id == uid].set_index(["sensor_id", "hour"])
            mu = np.zeros((24, len(ids), len(METRICS)), np.float32)
            sd = np.ones_like(mu)
            for k, m in enumerate(METRICS):
                piv_mu = d[f"{m}_mu"].unstack("hour").reindex(ids)
                piv_sd = d[f"{m}_sd"].unstack("hour").reindex(ids)
                mu[:, :, k] = piv_mu.to_numpy().T
                sd[:, :, k] = np.maximum(piv_sd.to_numpy().T, 1e-3)
            xy = np.array([[us.cells[c]["x"], us.cells[c]["y"]] for c in ids])
            self.base[uid] = {"ids": ids, "mu": mu, "sd": sd, "xy": xy,
                              "pop": np.array([us.cells[c]["base_population"] for c in ids], np.float32),
                              "com": np.array([us.cells[c]["district_id"] in COMMERCIAL for c in ids]),
                              "district": [us.cells[c]["district_id"] for c in ids]}
        ib = self.con.execute(f"""
            SELECT universe_id::VARCHAR u, facility_id::VARCHAR f, resource_type::VARCHAR r,
                   avg(delta) mu, stddev_samp(delta) sd, quantile_cont(abs(delta), 0.999) p999
            FROM read_parquet('{inv}') GROUP BY ALL""").df()
        self.inv_base = {(r.u, r.f, r.r): (float(r.mu), float(r.sd), float(r.p999)) for r in ib.itertuples()}
        self.baseline_ms = round((time.perf_counter() - t0) * 1000, 1)

    # ---------------------------------------------------------------- stream
    def ingest_tick(self, uid: str, tick: int):
        """Generate this tick's readings (ground truth drives the anomalies) and store them."""
        t0 = time.perf_counter()
        b, us = self.base[uid], self.mv.universes[uid]
        hour = np.array([(tick % TICKS_PER_DAY) * C.SIM_MINUTES_PER_TICK / 60.0])
        n = len(b["ids"])
        flux, strain, power, distress, crowd = (np.asarray(a, np.float32).ravel() for a in
                                                baseline_signal(hour, b["pop"][None, :], b["com"][None, :], self.rng, (1, n)))
        for g in us.ground_truth:
            if not g["active"]:
                continue
            reach = max(g["radius_km"], 0.3) * 1000  # sensors pick up shocks a little beyond tiny incidents
            d2 = ((b["xy"][:, 0] - g["x"]) ** 2 + (b["xy"][:, 1] - g["y"]) ** 2) / reach ** 2
            f = g["severity"] * np.exp(-2.0 * d2)
            t = g["event_type"]
            if t in ("DIMENSIONAL_BREACH", "PORTAL_FAILURE"):
                flux += 3.0 * f
            if t == "ALIEN_INVASION":
                flux += 0.6 * f
                strain += 0.35 * f
            if t == "INFRASTRUCTURE_COLLAPSE":
                strain += 0.6 * f
            if t == "ENERGY_DISRUPTION":
                power -= 0.45 * f
            distress += self.rng.poisson(b["pop"] / 300.0 * f).astype(np.float32)
            crowd += 0.8 * f
        hi = int(hour[0]) % 24
        vals = np.stack([flux, strain, power, distress, crowd], axis=1)
        z = (vals - b["mu"][hi]) / b["sd"][hi]
        score = np.max(np.stack([z[:, 0], z[:, 1], -z[:, 2], z[:, 3] / 1.5], axis=1), axis=1)
        self.latest[uid] = {"tick": tick, "z": z, "score": score, "vals": vals}
        df = pd.DataFrame({"tick": tick, "universe_id": uid, "sensor_id": b["ids"], "district_id": b["district"],
                           "flux": flux, "strain": strain, "power": power, "distress": distress, "crowd": crowd,
                           "score": score})
        self.con.register("batch", df)
        self.con.execute("INSERT INTO live SELECT * FROM batch").fetchall()
        self.con.unregister("batch")
        self.rows_ingested += n
        self.last_ingest_ms = round((time.perf_counter() - t0) * 1000, 2)

    def prune(self, keep_ticks: int = 288):
        self.con.execute(f"DELETE FROM live WHERE tick < {self.mv.tick - keep_ticks}").fetchall()

    # ------------------------------------------------------------- analytics
    def detect_hotspots(self, uid: str) -> list[dict]:
        lt = self.latest.get(uid)
        if lt is None:
            return []
        b, us = self.base[uid], self.mv.universes[uid]
        mask = lt["score"] > ANOMALY_Z
        if mask.sum() < 2:
            self.hotspots[uid] = []
            return []
        pts = b["xy"][mask]
        labels = DBSCAN(eps=320, min_samples=2).fit_predict(pts)
        idx = np.flatnonzero(mask)
        out = []
        for lab in sorted(set(labels) - {-1}):
            members = idx[labels == lab]
            ids = [b["ids"][i] for i in members]
            z = lt["z"][members]
            signal = METRICS[int(np.argmax([z[:, 0].mean(), z[:, 1].mean(), -z[:, 2].mean(), z[:, 3].mean() / 1.5]))]
            from ..geo import xy_to_lonlat
            cx, cy = b["xy"][members].mean(axis=0)
            lon, lat = xy_to_lonlat(cx, cy)
            out.append({"hotspot_id": f"HS-{uid[-4:]}-{lab}", "sensors": len(ids), "lon": lon, "lat": lat,
                        "people_in_area": int(sum(us.cells[c]["population"] for c in ids)),
                        "vulnerable_in_area": int(sum(us.cells[c]["vulnerable_population"] for c in ids)),
                        "distress_calls": int(lt["vals"][members, 3].sum()), "dominant_signal": signal,
                        "max_score": round(float(lt["score"][members].max()), 1), "cells": ids})
        out.sort(key=lambda h: -h["people_in_area"])
        self.hotspots[uid] = out
        return out

    def corroborate(self, uid: str, x: float, y: float, radius_km: float, etype: str) -> dict:
        lt = self.latest.get(uid)
        if lt is None:
            return {"corroborated": False, "sensors": 0, "max_z": 0.0}
        b = self.base[uid]
        d = np.hypot(b["xy"][:, 0] - x, b["xy"][:, 1] - y)
        near = d <= max(radius_km * 1000, 250)  # evidence must be inside the CLAIMED zone
        z = lt["z"][near]
        if etype in ("DIMENSIONAL_BREACH", "PORTAL_FAILURE"):
            sig = z[:, 0]
        elif etype == "INFRASTRUCTURE_COLLAPSE":
            sig = z[:, 1]
        elif etype == "ENERGY_DISRUPTION":
            sig = -z[:, 2]
        else:
            sig = np.maximum(z[:, 1], z[:, 3] / 1.5)
        hits = int((sig > ANOMALY_Z).sum())
        need = 1 if radius_km < 0.35 else 2
        return {"corroborated": hits >= need, "sensors": hits, "needed": need,
                "max_z": round(float(sig.max()) if len(sig) else 0.0, 1)}

    def inventory_plausible(self, uid, fid, res, cur, new, storage_cap) -> dict:
        mu, sd, p999 = self.inv_base.get((uid, fid, res), (0.0, max(cur * 0.01, 1.0), max(cur * 0.05, 5.0)))
        delta = new - cur
        z = (delta - mu) / max(sd, 1e-6)
        limit = max(C.INVENTORY_SIGMA_LIMIT * sd + abs(mu), 1.5 * p999)
        if storage_cap is not None and new > storage_cap:
            return {"ok": False, "z": round(z, 1), "why": f"exceeds storage capacity {storage_cap}"}
        if abs(delta) > limit:
            return {"ok": False, "z": round(z, 1),
                    "why": f"|change| {abs(delta):.0f} > limit {limit:.0f} learnt from 7-day history (z={z:.1f})"}
        return {"ok": True, "z": round(z, 1), "why": ""}

    # ---------------------------------------------------------- forecasting
    def record_burn(self, uid, fid, res, used):
        k = (uid, fid, res)
        self.burn[k] = 0.8 * self.burn.get(k, used) + 0.2 * used

    def depletion(self, uid: str, limit: int = 12) -> list[dict]:
        us = self.mv.universes[uid]
        out = []
        for (u, fid, res), rate in self.burn.items():
            if u != uid or rate <= 0:
                continue
            f = us.facilities[fid]
            avail = f["inventory"].get(res, {}).get("available", 0)
            hours = avail / rate * C.SIM_MINUTES_PER_TICK / 60
            out.append({"facility_id": fid, "facility_name": f["facility_name"], "resource": res,
                        "available": int(avail), "burn_per_hour": round(rate * 60 / C.SIM_MINUTES_PER_TICK, 1),
                        "hours_left": round(hours, 1)})
        out.sort(key=lambda r: r["hours_left"])
        return out[:limit]

    # ---------------------------------------------------------- SQL presets
    PRESETS = {
        "district_pulse": ("Live district pulse (last tick)", """
            SELECT district_id, count(*) sensors, round(avg(score),2) avg_anomaly,
                   sum(CASE WHEN score > 4 THEN 1 ELSE 0 END) anomalous, sum(distress)::INT distress_calls,
                   round(avg(power),3) grid_power
            FROM live WHERE universe_id = ? AND tick = (SELECT max(tick) FROM live WHERE universe_id = ?)
            GROUP BY district_id ORDER BY anomalous DESC, district_id"""),
        "distress_trend": ("Distress calls per tick, last 24 ticks", """
            SELECT tick, sum(distress)::INT distress_calls, sum(CASE WHEN score > 4 THEN 1 ELSE 0 END) anomalous_sensors
            FROM live WHERE universe_id = ? AND tick > (SELECT max(tick) FROM live WHERE universe_id = ?) - 24
            GROUP BY tick ORDER BY tick"""),
        "top_sensors": ("Most anomalous sensors now", """
            SELECT sensor_id, district_id, round(score,1) score, round(flux,2) flux, round(strain,2) strain,
                   round(power,2) power, distress::INT distress
            FROM live WHERE universe_id = ? AND tick = (SELECT max(tick) FROM live WHERE universe_id = ?)
            ORDER BY score DESC LIMIT 10"""),
    }

    def run_preset(self, name: str, uid: str):
        title, sql = self.PRESETS[name]
        t0 = time.perf_counter()
        df = self.con.execute(sql, [uid, uid]).df()
        return {"title": title, "sql": " ".join(sql.split()), "columns": list(df.columns),
                "rows": df.astype(object).where(df.notna(), None).values.tolist(),
                "ms": round((time.perf_counter() - t0) * 1000, 2)}

    def stats(self) -> dict:
        live_rows = self.con.execute("SELECT count(*) FROM live").fetchall()[0][0]
        return {"history_rows": int(self.history_rows), "live_rows_retained": int(live_rows),
                "rows_ingested": int(self.rows_ingested), "last_ingest_ms": self.last_ingest_ms,
                "baseline_build_ms": self.baseline_ms,
                "sensors": int(sum(len(b["ids"]) for b in self.base.values()))}
