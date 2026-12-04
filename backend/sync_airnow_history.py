"""Backfill daily AQI history from AirNow into Supabase."""
import argparse
import os
import sys
from pathlib import Path

import pandas as pd
import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / "backend" / ".env")
sys.path.insert(0, str(ROOT / "model" / "src"))
import airnow  # noqa: E402
from config import DATA_DIR, aqi_category  # noqa: E402


def sync(days_back):
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set DATABASE_URL before importing AirNow history")

    airnow.build(days_back)
    daily = pd.read_parquet(DATA_DIR / "airnow_county.parquet")
    daily["date"] = pd.to_datetime(daily["date"]).dt.date
    sites_path = DATA_DIR / "airnow_sites.parquet"
    sites = pd.read_parquet(sites_path) if sites_path.exists() else pd.DataFrame()
    if not sites.empty:
        sites["date"] = pd.to_datetime(sites["date"]).dt.date

    with psycopg.connect(
        database_url, sslmode="require", connect_timeout=10
    ) as conn, conn.cursor() as cur:
        cur.execute('SELECT county_code, county_name FROM "Counties"')
        county_names = {int(code): name for code, name in cur.fetchall()}
        unknown = set(daily["county_code"].astype(int)) - set(county_names)
        if unknown:
            raise RuntimeError(f"AirNow has counties missing from Supabase Counties: {sorted(unknown)}")

        cur.executemany(
            """INSERT INTO aqi_metrics
                   (county_name, county_code, date, aqi, category, defining_parameter)
               VALUES (%s, %s, %s, %s, %s, %s)
               ON CONFLICT (county_code, date) DO NOTHING""",
            (
                (county_names[int(row.county_code)], int(row.county_code), row.date,
                 int(row.aqi), aqi_category(row.aqi),
                 None if pd.isna(row.defining_parameter) else row.defining_parameter)
                for row in daily.itertuples()
                if pd.notna(row.aqi)
            ),
        )

        pollutant_rows = []
        for row in daily.to_dict("records"):
            for column in daily.columns:
                if column.startswith("aqi_"):
                    value = row[column]
                    if pd.notna(value):
                        pollutant_rows.append((
                            int(row["county_code"]), row["date"], column[4:], int(value),
                        ))
        if pollutant_rows:
            cur.executemany(
                """INSERT INTO pollutant_daily (county_code, date, pollutant, aqi)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (county_code, date, pollutant) DO NOTHING""",
                pollutant_rows,
            )

        if not sites.empty:
            cur.executemany(
                """INSERT INTO monitor_readings
                       (full_aqsid, date, pollutant, site, aqi, lat, lon, county_code)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (full_aqsid, date, pollutant) DO UPDATE SET
                       aqi = EXCLUDED.aqi, site = EXCLUDED.site,
                       lat = EXCLUDED.lat, lon = EXCLUDED.lon""",
                (
                    (row.full_aqsid, row.date, row.pollutant, row.site, int(row.aqi),
                     float(row.lat), float(row.lon), int(row.county_code))
                    for row in sites.itertuples()
                    if pd.notna(row.aqi)
                ),
            )

        cur.execute(
            """SELECT COUNT(*) FROM aqi_metrics
               WHERE date >= CURRENT_DATE - %s::integer
                 AND date < CURRENT_DATE""",
            (days_back,),
        )
        stored_days = cur.fetchone()[0]

    print(f"AirNow sync complete; {stored_days} daily AQI rows exist in the requested date range.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=245,
                        help="number of days to fetch (default: 245, from April 1, 2026)")
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days must be at least 1")
    sync(args.days)
