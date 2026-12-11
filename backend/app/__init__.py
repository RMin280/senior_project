"""Flask REST API for the Pollution Analyzer.

Endpoints (all JSON, all GET):
  /api/health
  /api/counties                          every county with EPA data + latest AQI
  /api/counties/<code>                   one county
  /api/counties/<code>/history?start=&end=   daily AQI (default: last 365 days)
  /api/counties/<code>/forecast          tomorrow's AQI forecast
  /api/forecast                          forecasts for all counties
  /api/zip/<zip>                         zip -> county, latest AQI, forecast
  /api/model                             model accuracy numbers
  /api/counties/<code>/summary           long-term "is the air good here?" summary
  /api/counties/<code>/pollutants?days=  daily AQI per pollutant (ozone, PM2.5, PM10)
  /api/map                               every monitor's latest AQI, for the heatmap
  /api/rankings                          every county by Clean Air Score
  /api/models/comparison                 all model types compared on the test set
  /api/models/predictions/<code>         each model's test predictions for a county
  /demo/                                 presentation demo page
"""
import re
import os
from datetime import timedelta
from pathlib import Path

import pandas as pd
from flask import Flask, jsonify, redirect, request, send_from_directory
from flask_cors import CORS
from dotenv import load_dotenv
from werkzeug.exceptions import HTTPException

from .store import ROOT, DataStore
from .database import AirQualityDatabase, central_today

DEMO_DIR = ROOT / "backend" / "demo"
if not DEMO_DIR.is_dir():
    DEMO_DIR = ROOT / "demo"
load_dotenv(ROOT / "backend" / ".env")

DEFAULTS = {
    "DATA_DIR": ROOT / "model" / "data",
    "MODEL_PATH": ROOT / "model" / "artifacts" / "model.joblib",
    "METRICS_PATH": ROOT / "model" / "reports" / "metrics.json",
    "ZIP_PATH": ROOT / "backend" / "data" / "zip_county.csv",
    "COMPARISON_PATH": ROOT / "model" / "reports" / "model_comparison.json",
    "COMPARISON_PREDS_PATH": ROOT / "model" / "artifacts" / "comparison_predictions.parquet",
    "CORS_ORIGINS": ["http://localhost:3000"],
    "DATABASE_URL": os.environ.get("DATABASE_URL"),
}


MAX_HISTORY_DAYS = 366 * 15  # the data starts in 2015
FRESH_DAYS = 7  # /api/health checks every county has each of the last N full days


def error(status, message):
    return jsonify({"error": message}), status


def parse_day(value):
    """A query-string date as a datetime.date; None if missing or empty. Raises ValueError
    for anything else that isn't a plain calendar date (NaT, time-zone offsets)."""
    if not value:
        return None
    try:
        t = pd.Timestamp(value)
    except (ValueError, TypeError) as e:
        raise ValueError(value) from e
    if pd.isna(t) or t.tzinfo is not None:
        raise ValueError(value)
    return t.date()


def date_range(args):
    """(start, end) dates from the query string, or raises ValueError with the message."""
    try:
        start, end = parse_day(args.get("start")), parse_day(args.get("end"))
    except ValueError:
        raise ValueError("start/end must be dates like 2025-01-31")
    if start and end and start > end:
        raise ValueError("start must be before end")
    return start, end


def freshness(county_days, codes, newest, today):
    """Data freshness for /api/health from the (county_code, date) pairs stored for the
    last FRESH_DAYS full days. Today may still be partial, so it isn't checked."""
    have = set(county_days)
    days = [today - timedelta(days=k) for k in range(FRESH_DAYS, 0, -1)]
    missing = {d.strftime("%Y-%m-%d"): n for d in days
               if (n := sum((c, d) not in have for c in codes))}
    return {"data_through": newest.strftime("%Y-%m-%d") if newest else None,
            "stale": newest is None or newest < today - timedelta(days=1),
            "missing_days": missing,
            "counties_missing_days": sum(any((c, d) not in have for d in days)
                                         for c in codes)}


def create_app(overrides=None):
    app = Flask(__name__)
    app.config.update(DEFAULTS)
    app.config.update(overrides or {})
    CORS(app, origins=app.config["CORS_ORIGINS"])

    database = None
    if app.config["DATABASE_URL"]:
        database = AirQualityDatabase(app.config["DATABASE_URL"])
    elif not app.config.get("TESTING"):
        raise RuntimeError("Set DATABASE_URL to the Supabase PostgreSQL connection string")

    store = DataStore(Path(app.config["DATA_DIR"]), Path(app.config["MODEL_PATH"]),
                      Path(app.config["METRICS_PATH"]), Path(app.config["ZIP_PATH"]),
                      app.config.get("COMPARISON_PATH"),
                      app.config.get("COMPARISON_PREDS_PATH"), database=database)
    app.extensions["store"] = store

    @app.errorhandler(HTTPException)
    def http_error(e):
        return error(e.code, e.description)

    @app.errorhandler(500)
    def server_error(_):
        return error(500, "internal server error")

    @app.get("/")
    def index():
        return redirect("/demo/")

    @app.get("/demo/")
    def demo():
        return send_from_directory(DEMO_DIR, "index.html")

    @app.get("/demo/<path:name>")
    def demo_file(name):
        return send_from_directory(DEMO_DIR, name)

    def county_or_404(code):
        return store.has_county(code)

    def recent_county_days(first_day):
        """(county_code, date) pairs from `first_day` on, and the newest stored day."""
        if store.database:
            return store.database.recent_county_days(first_day)
        a = store.aqi[store.aqi["date"] >= pd.Timestamp(first_day)]
        newest = store.aqi["date"].max()
        return (list(zip(a["county_code"].astype(int), a["date"].dt.date)),
                None if pd.isna(newest) else newest.date())

    @app.get("/api/health")
    def health():
        today = central_today()
        pairs, newest = recent_county_days(today - timedelta(days=FRESH_DAYS))
        codes = [c["county_code"] for c in store.list_counties()]
        return jsonify({"status": "ok", "counties": len(codes),
                        **freshness(pairs, codes, newest, today)})

    @app.get("/api/counties")
    def counties():
        return jsonify(store.list_counties())

    @app.get("/api/counties/<int:code>")
    def county(code):
        if not county_or_404(code):
            return error(404, f"no data for county {code}")
        return jsonify(store.county(code))

    @app.get("/api/counties/<int:code>/history")
    def history(code):
        if not county_or_404(code):
            return error(404, f"no data for county {code}")
        try:
            start, end = date_range(request.args)
        except ValueError as e:
            return error(400, str(e))
        if start and ((end or central_today()) - start).days > MAX_HISTORY_DAYS:
            return error(400, f"at most {MAX_HISTORY_DAYS} days of history per request")
        return jsonify(store.history(code, start, end))

    @app.get("/api/counties/<int:code>/forecast")
    def county_forecast(code):
        if not county_or_404(code):
            return error(404, f"no data for county {code}")
        fc = store.forecast(code)
        if fc is None:
            return error(404, f"county {code} has no recent data, so no forecast")
        return jsonify(fc)

    @app.get("/api/forecast")
    def all_forecasts():
        return jsonify(store.all_forecasts())

    @app.get("/api/zip/<zip_code>")
    def by_zip(zip_code):
        if not re.fullmatch(r"[0-9]{5}", zip_code):
            return error(400, "zip code must be 5 digits")
        result = store.lookup_zip(zip_code)
        if result is None:
            return error(404, f"{zip_code} is not a Texas zip code")
        return jsonify(result)

    @app.get("/api/model")
    def model_info():
        return jsonify(store.model_info())

    @app.get("/api/counties/<int:code>/summary")
    def county_summary(code):
        s = store.summary(code) if county_or_404(code) else None
        if s is None:
            return error(404, f"no summary for county {code}")
        return jsonify(s)

    @app.get("/api/counties/<int:code>/pollutants")
    def pollutants(code):
        if not county_or_404(code):
            return error(404, f"no data for county {code}")
        try:
            days = int(request.args.get("days", 30))
        except ValueError:
            return error(400, "days must be a number")
        if not 1 <= days <= 3650:
            return error(400, "days must be from 1 to 3650")
        p = store.pollutant_history(code, days)
        if p is None:
            return error(404, "no per-pollutant data: run model/src/update_data.py")
        return jsonify(p)

    @app.get("/api/map")
    def map_points():
        m = store.map_points()
        if m is None:
            return error(404, "no monitor data: run model/src/update_data.py")
        return jsonify(m)

    @app.get("/api/rankings")
    def rankings():
        return jsonify(store.rankings())

    @app.get("/api/models/comparison")
    def model_comparison():
        c = store.model_comparison()
        if c is None:
            return error(404, "run model/src/compare_models.py first")
        return jsonify(c)

    @app.get("/api/models/predictions/<int:code>")
    def model_predictions(code):
        try:
            start, end = date_range(request.args)
        except ValueError as e:
            return error(400, str(e))
        p = store.model_predictions(code, start, end)
        if p is None:
            return error(404, "run model/src/compare_models.py first")
        if not p["dates"]:
            return error(404, f"no test predictions for county {code}")
        return jsonify(p)

    return app
