"""Fetch current Google Air Quality readings for Texas counties and store new timestamps."""
import os
import sys
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / "backend" / ".env")
sys.path.insert(0, str(ROOT / "model" / "src"))
from config import aqi_category  # noqa: E402
from app.aqi import pollutant_name  # noqa: E402

GOOGLE_URL = "https://airquality.googleapis.com/v1/currentConditions:lookup"


def parse_response(county_code, response):
    observed_at = pd.Timestamp(response["dateTime"])
    indexes = response.get("indexes", [])
    usa_index = next((index for index in indexes if index.get("code") == "usa_epa"), None)
    selected_index = usa_index or next(
        (index for index in indexes if index.get("code") == "uaqi"), None)
    if selected_index is None or selected_index.get("aqi") is None:
        raise ValueError(f"Google response has no supported AQI index for county {county_code}")
    aqi = int(selected_index["aqi"])
    return {
        "county_code": int(county_code),
        "observed_at": observed_at.to_pydatetime(),
        "aqi": aqi,
        "category": aqi_category(aqi) if usa_index else (
            selected_index.get("category") or aqi_category(aqi)),
        # As the EPA data names it ("PM2.5", not "pm25"), so the model's features match
        "dominant_pollutant": pollutant_name(selected_index.get("dominantPollutant")),
        "indexes": indexes,
        "pollutants": response.get("pollutants", []),
    }


def sync():
    api_key = os.environ.get("GOOGLE_AIR_QUALITY_API_KEY")
    database_url = os.environ.get("DATABASE_URL")
    if not api_key:
        raise RuntimeError("Set GOOGLE_AIR_QUALITY_API_KEY before running the realtime sync")
    if not database_url:
        raise RuntimeError("Set DATABASE_URL before running the realtime sync")

    from app.database import AirQualityDatabase

    database = AirQualityDatabase(database_url)
    counties = database.load_counties()
    saved = 0
    with requests.Session() as session:
        for row in counties.itertuples(index=False):
            response = session.post(
                GOOGLE_URL,
                params={"key": api_key},
                json={
                    "location": {"latitude": float(row.lat), "longitude": float(row.lon)},
                    "universalAqi": True,
                    "extraComputations": ["LOCAL_AQI", "POLLUTANT_CONCENTRATION"],
                },
                headers={"X-Goog-FieldMask": "dateTime,indexes,pollutants"},
                timeout=30,
            )
            response.raise_for_status()
            reading = parse_response(row.county_code, response.json())
            saved += database.insert_realtime_if_new(reading)
    print(f"Saved {saved} new readings for {len(counties)} counties.")


if __name__ == "__main__":
    sync()
