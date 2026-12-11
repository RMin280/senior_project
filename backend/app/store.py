"""Loads data + the trained model once at startup and answers queries from memory.

Data comes from the model pipeline's files for now. When the PostgreSQL
database exists, only this file needs to change: swap the parquet reads for SQL.
"""
import json
import logging
import math
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if not (ROOT / "model" / "src").is_dir():
    ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "model" / "src"))

from config import aqi_category  # noqa: E402  (model/src)
from features import load_aqi  # noqa: E402
from predict import latest_forecasts, load_model  # noqa: E402

from .aqi import local_day  # noqa: E402
from .livability import county_summaries  # noqa: E402

log = logging.getLogger(__name__)

# How often a long-running process looks for new rows in the database (M1). With a
# database.data_version() hook it only reloads when the version changes; without one it
# reloads on this schedule. A new Central-time day always triggers a reload.
REFRESH_SECONDS = 60 * 60
VERSION_CHECK_SECONDS = 10 * 60
RETRY_SECONDS = 60


def central_today():
    """Today's Texas (Central) calendar day, the same clock as database.central_today()."""
    return local_day(datetime.now(timezone.utc))


def _round_half_up(x):
    return int(math.floor(x + 0.5))


def _day(value, name):
    """A date filter from a str/date/None; ValueError for anything that isn't a plain day."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        ts = pd.Timestamp(value)
    except (ValueError, TypeError, OverflowError) as e:
        raise ValueError(f"{name} must be a date like 2025-01-31") from e
    if pd.isna(ts) or ts.tzinfo is not None:
        raise ValueError(f"{name} must be a date like 2025-01-31")
    return ts.normalize()


def _haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return 6371 * 2 * np.arcsin(np.sqrt(a))


class DataStore:
    """Forecasts are computed lazily and kept fresh (M1/A1): they are recomputed when the
    Central-time day changes and, with a database, when new rows arrive (see
    REFRESH_SECONDS). Only counties whose newest complete day is today or yesterday get
    one, and forecast_date is always tomorrow.

    With a database, today's row is Google's day in progress, so it is never a forecast
    input. The parquet files (tests, local runs) are a fixed snapshot of complete EPA
    days, so "today" is the snapshot's newest day unless `clock` says otherwise.

    clock: optional () -> date, for tests.
    """

    def __init__(self, data_dir: Path, model_path: Path, metrics_path: Path,
                 zip_path: Path, comparison_path: Path = None,
                 comparison_preds_path: Path = None, database=None, clock=None):
        self.database = database
        self.data_dir = Path(data_dir)
        self._clock = clock
        self._lock = threading.RLock()
        # Per-pollutant AQI by county and by monitor (AirNow, optional)
        an_county, an_sites = self.data_dir / "airnow_county.parquet", self.data_dir / "airnow_sites.parquet"
        self.pollutants = (
            pd.read_parquet(an_county) if not database and an_county.exists() else None)
        self.sites = pd.read_parquet(an_sites) if not database and an_sites.exists() else None
        if database:
            counties = database.load_counties()
            self.zips = pd.DataFrame()
        else:
            counties = pd.read_csv(self.data_dir / "counties.csv")
            self.zips = pd.read_csv(zip_path, dtype={"zip": str}).set_index("zip")
        counties = counties.set_index("county_code")
        counties.index = counties.index.astype(int)
        # "Counties".lat/long may be numeric (Decimal): make them floats once
        counties[["lat", "lon"]] = counties[["lat", "lon"]].astype(float)
        self._county_base = counties.sort_index()
        self.metrics = json.loads(Path(metrics_path).read_text())
        self.bundle = load_model(model_path)

        self._data_version = self._version()
        if database:
            # Loaded on the first request that needs forecasts (_ensure_fresh sees no
            # forecast day yet), not at startup: a cold start then answers /api/map,
            # history and pollutants without waiting for history + forecasts.
            self._forecast_day = None
            self._next_check = 0.0
        else:
            self._load()
            self._recompute(self._today())

        # Model comparison results are optional (made by model/src/compare_models.py)
        self.comparison = None
        if comparison_path and Path(comparison_path).exists():
            self.comparison = json.loads(Path(comparison_path).read_text())
        self.comparison_preds = None
        if comparison_preds_path and Path(comparison_preds_path).exists():
            self.comparison_preds = pd.read_parquet(comparison_preds_path)

    # ---------- freshness ----------
    def _today(self):
        if self._clock:
            return pd.Timestamp(self._clock()).date()
        if self.database:
            return central_today()
        return self._data_end.date()  # a snapshot is "as of" its newest day

    def _version(self):
        hook = getattr(self.database, "data_version", None)
        return hook() if callable(hook) else None

    def _load(self):
        """Read the daily AQI and weather (database or parquet files)."""
        db = self.database
        aqi = db.load_daily() if db else load_aqi(self.data_dir)
        self.weather = (db.load_weather() if db
                        else pd.read_parquet(self.data_dir / "weather.parquet"))
        self.aqi = aqi.sort_values(["county_code", "date"])
        self._data_end = self.aqi["date"].max()
        self._loaded_on = self._today() if db else None
        self._next_check = time.monotonic() + (
            VERSION_CHECK_SECONDS if self._data_version is not None else REFRESH_SECONDS)

    def _complete_through(self, today):
        if not self.database:
            return pd.Timestamp(today)
        # Rows from the day the data was loaded on were days in progress at that time
        return pd.Timestamp(min(today, self._loaded_on)) - pd.Timedelta(days=1)

    def _recompute(self, today):
        """Everything derived from self.aqi, built first and then swapped in."""
        counties = self._county_base.copy()
        latest = self.aqi.groupby("county_code").tail(1).copy()
        latest["county_code"] = latest["county_code"].astype(int)
        latest = latest.set_index("county_code")
        counties["latest_date"] = latest["date"]
        counties["latest_aqi"] = latest["aqi"]
        fc = latest_forecasts(self.bundle, self.aqi, self.weather, today,
                              self._complete_through(today), counties["county_name"])
        forecasts = {int(r.county_code): self._forecast_dict(r) for r in fc.itertuples()}
        counties["active"] = counties.index.isin(list(forecasts))
        summaries = county_summaries(self.aqi)
        self.counties, self.forecasts, self.summaries = counties, forecasts, summaries
        self._forecast_day = today

    def refresh(self):
        """Reload the data and recompute now (e.g. right after a sync in this process)."""
        with self._lock:
            self._data_version = self._version()
            self._load()
            self._recompute(self._today())

    def _ensure_fresh(self):
        """Lazily recompute: always (blocking) on a new Central day; in the background of
        one request when new database rows may have arrived."""
        today = self._today()
        if today != self._forecast_day:
            with self._lock:
                if today == self._forecast_day:
                    return  # another thread just did it
                try:
                    if self.database:
                        self._data_version = self._version()
                        self._load()
                except Exception:  # keep serving; the old rows drop out as they age
                    log.exception("reloading data failed; recomputing from memory")
                    self._next_check = time.monotonic() + RETRY_SECONDS
                self._recompute(today)
            return
        if not self.database or time.monotonic() < self._next_check:
            return
        if not self._lock.acquire(blocking=False):
            return  # someone else is refreshing; serve the current forecasts
        try:
            if time.monotonic() < self._next_check:
                return
            version = self._version()
            if version is None or version != self._data_version:
                self._data_version = version
                self._load()
                self._recompute(today)
            else:
                self._next_check = time.monotonic() + VERSION_CHECK_SECONDS
        except Exception:
            log.exception("checking for new data failed")
            self._next_check = time.monotonic() + RETRY_SECONDS
        finally:
            self._lock.release()

    @property
    def data_end(self):
        self._ensure_fresh()
        return self._data_end

    # ---------- helpers ----------
    @staticmethod
    def _forecast_dict(r):
        return {"county_code": int(r.county_code), "county_name": r.county_name,
                "forecast_date": str(r.forecast_date), "predicted_aqi": int(r.predicted_aqi),
                "category": r.category, "expected_error": float(r.expected_error)}

    def _county_dict(self, code, counties=None, forecasts=None):
        counties = self.counties if counties is None else counties
        forecasts = self.forecasts if forecasts is None else forecasts
        c = counties.loc[code]
        aqi = None if pd.isna(c["latest_aqi"]) else int(c["latest_aqi"])
        return {"county_code": int(code), "county_name": c["county_name"],
                "lat": round(float(c["lat"]), 4), "lon": round(float(c["lon"]), 4),
                "latest_date": (None if pd.isna(c["latest_date"])
                                else c["latest_date"].strftime("%Y-%m-%d")),
                "latest_aqi": aqi,
                "latest_category": aqi_category(aqi) if aqi is not None else None,
                # The same rule as the forecasts themselves, so the two never disagree
                "has_forecast": int(code) in forecasts}

    # ---------- queries ----------
    def has_county(self, code: int) -> bool:
        # In memory, loaded from "Counties" at startup: saves a DB round trip per request
        self._ensure_fresh()
        return code in self.counties.index

    def list_counties(self):
        # Answered from memory in both modes (P3): "Counties" and each county's newest
        # row are loaded with the daily AQI, and has_forecast follows the forecasts
        self._ensure_fresh()
        counties, forecasts = self.counties, self.forecasts
        return [self._county_dict(c, counties, forecasts) for c in counties.index]

    def county(self, code: int):
        self._ensure_fresh()
        if code not in self.counties.index:
            return None
        return self._county_dict(code)

    def history(self, code: int, start=None, end=None):
        if self.database:
            return self.database.history(code, start, end)
        h = self.aqi[self.aqi["county_code"] == code]
        end = pd.Timestamp(end) if end else h["date"].max()
        start = pd.Timestamp(start) if start else end - pd.Timedelta(days=365)
        h = h[(h["date"] >= start) & (h["date"] <= end)]
        return {"county_code": code, "start": start.strftime("%Y-%m-%d"),
                "end": end.strftime("%Y-%m-%d"),
                "points": [{"date": d.strftime("%Y-%m-%d"), "aqi": int(a),
                            "category": aqi_category(a), "driver": p}
                           for d, a, p in zip(h["date"], h["aqi"],
                                              h["defining_parameter"])]}

    def forecast(self, code: int):
        self._ensure_fresh()
        return self.forecasts.get(code)

    def all_forecasts(self):
        self._ensure_fresh()
        return list(self.forecasts.values())

    def lookup_zip(self, zip_code: str):
        """Zip -> its county. If that county has no forecast, use the nearest one that does."""
        self._ensure_fresh()
        if self.database:
            z = self.database.zip(zip_code)
            if z is None:
                return None
        else:
            if zip_code not in self.zips.index:
                return None
            z = self.zips.loc[zip_code]
        counties, forecasts = self.counties, self.forecasts
        home = int(z["county_code"])
        zip_lat, zip_lon = float(z["lat"]), float(z["lon"])
        used, distance = home, 0.0
        if home not in forecasts:
            # Candidates are counties WITH a forecast, so the fallback can't pick a county
            # that has none (possibly the home county itself, at distance 0)
            have = counties[counties.index.isin(list(forecasts))]
            if not have.empty:
                d = _haversine_km(zip_lat, zip_lon, have["lat"], have["lon"])
                used, distance = int(d.idxmin()), float(d.min())
        if used not in counties.index:
            return None
        return {"zip": zip_code, "zip_lat": round(zip_lat, 4),
                "zip_lon": round(zip_lon, 4), "home_county_code": home,
                "home_county_name": z["county_name"],
                "uses_nearest_county": used != home,
                "distance_km": round(distance, 1),
                # From memory, not a second query (P3)
                "county": self._county_dict(used, counties, forecasts),
                "forecast": forecasts.get(used)}

    def summary(self, code: int):
        self._ensure_fresh()
        s = self.summaries.get(code)
        if s is None:
            return None
        return {**s, "county_name": self.counties.loc[code, "county_name"]}

    def rankings(self):
        self._ensure_fresh()
        rows = []
        for code, s in self.summaries.items():
            c = self.counties.loc[code]
            rows.append({"county_code": code, "county_name": c["county_name"],
                         "lat": round(float(c["lat"]), 4), "lon": round(float(c["lon"]), 4),
                         "score": s["score"], "grade": s["grade"], "rank": s["rank"],
                         "median_aqi": s["median_aqi"], "pct_good": s["pct_good"],
                         "unhealthy_days_per_year": s["unhealthy_days_per_year"],
                         "trend": s["trend"]["direction"] if s["trend"] else None,
                         "reliable": s["reliable"]})
        # Reliable counties by rank first, then the limited-data ones
        return sorted(rows, key=lambda r: (r["rank"] is None, r["rank"] or 0))

    def pollutant_history(self, code: int, days: int = 30):
        """Daily AQI per pollutant (AirNow, 2021 on) for the last `days` days of data."""
        if self.database:
            return self.database.pollutant_history(code, days)
        if self.pollutants is None:
            return None
        p = self.pollutants[self.pollutants["county_code"] == code].sort_values("date")
        if p.empty:
            return {"county_code": code, "pollutants": {}, "latest": {}}
        p = p[p["date"] > p["date"].max() - pd.Timedelta(days=days)]
        series, latest = {}, {}
        for col in [c for c in p.columns if c.startswith("aqi_")]:
            s = p[["date", col]].dropna()
            if s.empty:
                continue
            name = col[4:]
            series[name] = [{"date": d.strftime("%Y-%m-%d"), "aqi": int(a)}
                            for d, a in zip(s["date"], s[col])]
            latest[name] = series[name][-1]
        return {"county_code": code, "pollutants": series, "latest": latest}

    def map_points(self):
        """Every monitor's AQI on the newest AirNow day (worst pollutant at that site)."""
        if self.database:
            return self.database.map_points()
        if self.sites is None:
            return None
        day = self.sites["date"].max()
        s = self.sites[self.sites["date"] == day]
        worst = s.loc[s.groupby("full_aqsid")["aqi"].idxmax()]
        return {"date": day.strftime("%Y-%m-%d"),
                "sites": [{"site": r.site, "lat": round(float(r.lat), 4),
                           "lon": round(float(r.lon), 4), "aqi": int(r.aqi),
                           "pollutant": r.pollutant, "county_code": int(r.county_code)}
                          for r in worst.itertuples()]}

    def model_comparison(self):
        return self.comparison

    def model_predictions(self, code: int, start=None, end=None):
        """start/end: date, str or None. Raises ValueError for a value that isn't a day
        (or start after end), so the route can answer 400."""
        start, end = _day(start, "start"), _day(end, "end")
        if start is not None and end is not None and start > end:
            raise ValueError("start must be before end")
        if self.comparison_preds is None:
            return None
        p = self.comparison_preds[self.comparison_preds["county_code"] == code]
        if start is not None:
            p = p[p["date"] >= start]
        if end is not None:
            p = p[p["date"] <= end]
        models = [c for c in p.columns
                  if c not in ("date", "county_code", "county_name", "actual")]
        # A day without an observed AQI (or a model's prediction) is null, not NaN
        return {"county_code": code, "models": models,
                "dates": [d.strftime("%Y-%m-%d") for d in p["date"]],
                "actual": [None if pd.isna(a) else _round_half_up(a) for a in p["actual"]],
                "predictions": {m: [None if pd.isna(v) else round(float(v), 1)
                                    for v in p[m]] for m in models}}

    def model_info(self):
        m = self.metrics
        return {"model": "LightGBM", "target": "next-day overall AQI",
                "test_period": [m["split"]["test_start"], m["split"]["test_end"]],
                "results": m["results"],
                "mae_improvement_vs_best_baseline": m["mae_improvement_vs_best_baseline"],
                "overall_expected_error": m["overall_expected_error"]}
