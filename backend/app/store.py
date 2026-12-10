"""Loads data + the trained model once at startup and answers queries from memory.

Data comes from the model pipeline's files for now. When the PostgreSQL
database exists, only this file needs to change: swap the parquet reads for SQL.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if not (ROOT / "model" / "src").is_dir():
    ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "model" / "src"))

from config import aqi_category  # noqa: E402  (model/src)
from features import build_features, load_aqi  # noqa: E402
from predict import forecast, load_model  # noqa: E402

from .livability import county_summaries  # noqa: E402

ACTIVE_DAYS = 60  # counties with no data in the last N days get no forecast


def _haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return 6371 * 2 * np.arcsin(np.sqrt(a))


class DataStore:
    def __init__(self, data_dir: Path, model_path: Path, metrics_path: Path,
                 zip_path: Path, comparison_path: Path = None,
                 comparison_preds_path: Path = None, database=None):
        self.database = database
        self.aqi = database.load_daily() if database else load_aqi(data_dir)
        weather = (
            database.load_weather() if database
            else pd.read_parquet(data_dir / "weather.parquet")
        )
        # Per-pollutant AQI by county and by monitor (AirNow, optional)
        an_county, an_sites = data_dir / "airnow_county.parquet", data_dir / "airnow_sites.parquet"
        self.pollutants = (
            pd.read_parquet(an_county) if not database and an_county.exists() else None)
        self.sites = pd.read_parquet(an_sites) if not database and an_sites.exists() else None
        if database:
            self.counties = database.load_counties().set_index("county_code")
            self.zips = pd.DataFrame()
        else:
            self.counties = pd.read_csv(data_dir / "counties.csv").set_index("county_code")
            self.zips = pd.read_csv(zip_path, dtype={"zip": str}).set_index("zip")
        self.metrics = json.loads(Path(metrics_path).read_text())
        bundle = load_model(model_path)

        self.aqi = self.aqi.sort_values(["county_code", "date"])
        self.data_end = self.aqi["date"].max()
        latest = self.aqi.groupby("county_code").tail(1).set_index("county_code")
        self.counties["latest_date"] = latest["date"]
        self.counties["latest_aqi"] = latest["aqi"]
        self.counties["active"] = (
            self.counties["latest_date"] >= self.data_end - pd.Timedelta(days=ACTIVE_DAYS))

        # Precompute tomorrow's forecast for every active county
        feats = build_features(self.aqi, weather)
        feats["county_name"] = feats["county_code"].astype(int).map(
            self.counties["county_name"])
        rows = feats[feats["aqi"].notna()].groupby("county_code", observed=True).tail(1)
        rows = rows[rows["county_code"].astype(int).isin(
            self.counties.index[self.counties["active"]])]
        fc = forecast(bundle, rows)
        self.forecasts = {int(r.county_code): self._forecast_dict(r)
                          for r in fc.itertuples()}

        self.summaries = county_summaries(self.aqi)

        # Model comparison results are optional (made by model/src/compare_models.py)
        self.comparison = None
        if comparison_path and Path(comparison_path).exists():
            self.comparison = json.loads(Path(comparison_path).read_text())
        self.comparison_preds = None
        if comparison_preds_path and Path(comparison_preds_path).exists():
            self.comparison_preds = pd.read_parquet(comparison_preds_path)

    # ---------- helpers ----------
    @staticmethod
    def _forecast_dict(r):
        return {"county_code": int(r.county_code), "county_name": r.county_name,
                "forecast_date": str(r.forecast_date), "predicted_aqi": int(r.predicted_aqi),
                "category": r.category, "expected_error": float(r.expected_error)}

    def _county_dict(self, code):
        c = self.counties.loc[code]
        aqi = None if pd.isna(c["latest_aqi"]) else int(c["latest_aqi"])
        return {"county_code": int(code), "county_name": c["county_name"],
                "lat": round(float(c["lat"]), 4), "lon": round(float(c["lon"]), 4),
                "latest_date": c["latest_date"].strftime("%Y-%m-%d"),
                "latest_aqi": aqi,
                "latest_category": aqi_category(aqi) if aqi is not None else None,
                "has_forecast": bool(c["active"])}

    # ---------- queries ----------
    def has_county(self, code: int) -> bool:
        # In memory, loaded from "Counties" at startup: saves a DB round trip per request
        return code in self.counties.index

    def list_counties(self):
        if self.database:
            return self.database.list_counties()
        return [self._county_dict(c) for c in self.counties.index]

    def county(self, code: int):
        if self.database:
            return self.database.county(code)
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
        return self.forecasts.get(code)

    def all_forecasts(self):
        return list(self.forecasts.values())

    def lookup_zip(self, zip_code: str):
        """Zip -> its county. If that county has no active monitor, use the nearest one that does."""
        if self.database:
            z = self.database.zip(zip_code)
            if z is None:
                return None
        else:
            if zip_code not in self.zips.index:
                return None
            z = self.zips.loc[zip_code]
        home = int(z["county_code"])
        if home in self.forecasts:
            used, distance = home, 0.0
        else:
            active = self.counties[self.counties["active"]]
            d = _haversine_km(z["lat"], z["lon"], active["lat"], active["lon"])
            used, distance = int(d.idxmin()), float(d.min())
        county = self.county(used)
        if county is None:
            return None
        return {"zip": zip_code, "zip_lat": round(float(z["lat"]), 4),
                "zip_lon": round(float(z["lon"]), 4), "home_county_code": home,
                "home_county_name": z["county_name"],
                "uses_nearest_county": used != home,
                "distance_km": round(distance, 1),
                "county": county,
                "forecast": self.forecasts.get(used)}

    def summary(self, code: int):
        s = self.summaries.get(code)
        if s is None:
            return None
        return {**s, "county_name": self.counties.loc[code, "county_name"]}

    def rankings(self):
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
        if self.comparison_preds is None:
            return None
        p = self.comparison_preds[self.comparison_preds["county_code"] == code]
        if start:
            p = p[p["date"] >= pd.Timestamp(start)]
        if end:
            p = p[p["date"] <= pd.Timestamp(end)]
        models = [c for c in p.columns
                  if c not in ("date", "county_code", "county_name", "actual")]
        return {"county_code": code, "models": models,
                "dates": [d.strftime("%Y-%m-%d") for d in p["date"]],
                "actual": p["actual"].round().astype(int).tolist(),
                "predictions": {m: p[m].round(1).tolist() for m in models}}

    def model_info(self):
        m = self.metrics
        return {"model": "LightGBM", "target": "next-day overall AQI",
                "test_period": [m["split"]["test_start"], m["split"]["test_end"]],
                "results": m["results"],
                "mae_improvement_vs_best_baseline": m["mae_improvement_vs_best_baseline"],
                "overall_expected_error": m["overall_expected_error"]}
