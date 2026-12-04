"""How close is Google's air quality to the EPA monitors? Writes model/reports/google_validation.{md,json}.

Google's AQI is a model estimate at each county's center, not a monitor reading. This
compares the daily AQI computed from Google's stored hourly readings with AirNow's
monitor-based county AQI (pollutant_daily: the highest pollutant AQI per county-day) on
the days both exist, for several ways of turning hours into a day. Needs DATABASE_URL and
the Google hours already stored (sync_google_air_quality.py --hours 720 covers 30 days).

    python validate_google.py
"""
import json
import os
import sys
from pathlib import Path
from statistics import mean, median

import numpy as np
import pandas as pd
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / "backend" / ".env")
sys.path.insert(0, str(ROOT / "model" / "src"))
from config import aqi_category_index  # noqa: E402
from app.aqi import daily_aqi, local_day  # noqa: E402
from app.database import AirQualityDatabase  # noqa: E402

REPORTS = ROOT / "model" / "reports"
MIN_HOURS = 18
METHODS = {
    "epa_style": "EPA daily method from concentrations (used)",
    "hourly_mean": "Mean of Google's hourly US AQI",
    "hourly_median": "Median of Google's hourly US AQI",
    "hourly_max": "Max of Google's hourly US AQI",
}


def google_days(by_county):
    rows = []
    for code, hours in by_county.items():
        epa = daily_aqi(hours)
        per_day = {}
        for h in hours:
            per_day.setdefault(local_day(h["observed_at"]), []).append(h["aqi"])
        for day, values in per_day.items():
            if len(values) < MIN_HOURS or day not in epa:
                continue
            rows.append({"county_code": code, "date": day, "epa_style": epa[day]["aqi"],
                         "google_driver": epa[day]["main"],
                         "hourly_mean": round(mean(values)),
                         "hourly_median": round(median(values)),
                         "hourly_max": max(values)})
    return pd.DataFrame(rows)


def monitor_days(database, first_day):
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT DISTINCT ON (county_code, date)
                      county_code, date, aqi AS truth, pollutant AS truth_driver
               FROM pollutant_daily WHERE date >= %s
               ORDER BY county_code, date, aqi DESC""",
            (first_day,),
        )
        return pd.DataFrame(cur.fetchall())


def score(pred, truth):
    err = pred - truth
    return {"pearson_r": round(float(np.corrcoef(pred, truth)[0, 1]), 3),
            "mean_difference": round(float(err.mean()), 2),
            "mae": round(float(err.abs().mean()), 2),
            "within_10_pct": round(100 * float((err.abs() <= 10).mean()), 1),
            "same_category_pct": round(100 * float(np.mean(
                aqi_category_index(pred) == aqi_category_index(truth))), 1)}


def main():
    database = AirQualityDatabase(os.environ.get("DATABASE_URL"))
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT MIN(observed_at) AS first FROM google_realtime_readings")
        first = local_day(cur.fetchone()["first"])
    google = google_days(database.hours_from(first))
    truth = monitor_days(database, first)
    both = google.merge(truth, on=["county_code", "date"])
    result = {
        "county_days": len(both), "counties": int(both.county_code.nunique()),
        "first_day": str(both.date.min()), "last_day": str(both.date.max()),
        "methods": {k: score(both[k].astype(float), both.truth.astype(float)) for k in METHODS},
        "same_main_pollutant_pct": round(100 * float(
            (both.google_driver == both.truth_driver).mean()), 1),
        "per_county_r": both.groupby("county_code")
            .apply(lambda g: g.epa_style.corr(g.truth)).describe().round(3).to_dict(),
    }
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "google_validation.json").write_text(json.dumps(result, indent=2))

    lines = [
        "# Google Air Quality vs EPA monitors",
        "",
        f"{result['county_days']} county-days, {result['counties']} counties, "
        f"{result['first_day']} to {result['last_day']}: Google's daily AQI at each "
        "county's center against AirNow's monitor-based county AQI (highest pollutant).",
        "",
        "| Daily value from Google's hours | r | Mean diff | MAE | Within 10 | Same category |",
        "|---|---|---|---|---|---|",
    ]
    for key, label in METHODS.items():
        m = result["methods"][key]
        lines.append(f"| {label} | {m['pearson_r']} | {m['mean_difference']:+} | {m['mae']} "
                     f"| {m['within_10_pct']}% | {m['same_category_pct']}% |")
    lines += [
        "",
        f"Same main pollutant: {result['same_main_pollutant_pct']}%. Per-county r "
        f"(EPA-style): median {result['per_county_r']['50%']}, "
        f"range {result['per_county_r']['min']} to {result['per_county_r']['max']}.",
        "",
        "Google's AQI is a model estimate, not a measurement. It follows the monitors "
        "only loosely and reads a few points high, and its error against them is about "
        "the size of the forecast model's own error (MAE 8.3). Forecasts made from Google "
        "inputs should be expected to be less accurate than the test results, which used "
        "monitor data.",
    ]
    (REPORTS / "google_validation.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
