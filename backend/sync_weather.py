"""Daily weather for every Texas county from the Open-Meteo forecast API into weather_metrics.

The forecast model reads today's and tomorrow's weather (wind, temperature, rain,
humidity), so this must run before forecasts are made. Each run stores the last
`--past-days` days and the next `--forecast-days` days, replacing earlier forecasts with
newer ones. Open-Meteo needs no key; requests are batched (many counties per call) and
are far below its free limit. Same variables, units and Central-time days as the model's
training data (model/src/config.py WEATHER_VARS).

    python sync_weather.py
"""
import argparse
import os
import sys
import time
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / "backend" / ".env")
sys.path.insert(0, str(ROOT / "model" / "src"))
from config import WEATHER_VARS  # noqa: E402

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
BATCH = 50  # counties per request


def _get(session, params):
    for attempt in range(5):
        response = session.get(FORECAST_URL, params=params, timeout=120)
        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(30 * (attempt + 1))
            continue
        response.raise_for_status()
        return response.json()
    response.raise_for_status()


def parse_batch(codes, payload):
    """One frame (county_code, date, WEATHER_VARS) from a multi-location response."""
    if isinstance(payload, dict):  # a single location comes back unwrapped
        payload = [payload]
    frames = []
    for code, place in zip(codes, payload):
        frame = pd.DataFrame(place["daily"]).rename(columns={"time": "date"})
        frame["county_code"] = int(code)
        frames.append(frame)
    out = pd.concat(frames, ignore_index=True)
    out["date"] = pd.to_datetime(out["date"]).dt.date
    return out[["county_code", "date", *WEATHER_VARS]]


def fetch(counties, past_days, forecast_days):
    frames = []
    with requests.Session() as session:
        for start in range(0, len(counties), BATCH):
            chunk = counties.iloc[start:start + BATCH]
            payload = _get(session, {
                "latitude": ",".join(f"{lat:.4f}" for lat in chunk["lat"]),
                "longitude": ",".join(f"{lon:.4f}" for lon in chunk["lon"]),
                "daily": ",".join(WEATHER_VARS),
                "timezone": "America/Chicago",
                "past_days": past_days,
                "forecast_days": forecast_days,
            })
            frames.append(parse_batch(chunk["county_code"].tolist(), payload))
    return pd.concat(frames, ignore_index=True)


def sync(past_days=7, forecast_days=3):
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set DATABASE_URL before running the weather sync")

    from app.database import AirQualityDatabase

    database = AirQualityDatabase(database_url)
    counties = database.load_counties().dropna(subset=["lat", "lon"])
    weather = fetch(counties, past_days, forecast_days)
    database.save_weather(weather)
    print(f"Saved {len(weather)} weather rows for {weather.county_code.nunique()} counties, "
          f"{weather.date.min()} to {weather.date.max()}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--past-days", type=int, default=7, help="up to 92")
    parser.add_argument("--forecast-days", type=int, default=3)
    args = parser.parse_args()
    sync(args.past_days, args.forecast_days)
