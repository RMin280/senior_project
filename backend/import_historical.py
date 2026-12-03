"""One-time import of the existing EPA/AirNow datasets into PostgreSQL."""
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
from config import DATA_DIR  # noqa: E402
from config import aqi_category  # noqa: E402
from features import load_aqi  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--zip-only", action="store_true",
        help="upsert county and ZIP lookup rows without re-importing AQI history",
    )
    args = parser.parse_args()

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set DATABASE_URL to your Supabase PostgreSQL connection string")

    counties_path = DATA_DIR / "counties.csv"
    zip_path = ROOT / "backend" / "data" / "zip_county.csv"
    if not counties_path.exists() or not zip_path.exists():
        raise FileNotFoundError("Run the model data setup and provide backend/data/zip_county.csv")

    counties = pd.read_csv(counties_path)
    zips = pd.read_csv(zip_path, dtype={"zip": str})
    aqi = load_aqi().copy()
    aqi["date"] = pd.to_datetime(aqi["date"]).dt.date
    with psycopg.connect(
        database_url, sslmode="require", connect_timeout=10
    ) as conn, conn.cursor() as cur:
        county_seed = pd.concat(
            [counties, zips.groupby("county_code", as_index=False).agg(
                county_name=("county_name", "first"), lat=("lat", "mean"), lon=("lon", "mean"))],
            ignore_index=True,
        ).drop_duplicates("county_code", keep="first")
        cur.executemany(
            """INSERT INTO "Counties" (county_code, county_name, lat, "long")
               OVERRIDING SYSTEM VALUE
               VALUES (%s, %s, %s, %s)
               ON CONFLICT (county_code) DO UPDATE SET
                   county_name = EXCLUDED.county_name,
                   lat = EXCLUDED.lat, "long" = EXCLUDED."long" """,
            county_seed[["county_code", "county_name", "lat", "lon"]].itertuples(
                index=False, name=None),
        )
        cur.executemany(
            """INSERT INTO zip_counties (zip, county_code, county_name, lat, lon)
               VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (zip) DO UPDATE SET county_code = EXCLUDED.county_code,
                   county_name = EXCLUDED.county_name, lat = EXCLUDED.lat, lon = EXCLUDED.lon""",
            zips[["zip", "county_code", "county_name", "lat", "lon"]].itertuples(
                index=False, name=None),
        )
        if args.zip_only:
            print(f"Imported {len(counties)} counties and {len(zips)} ZIP lookups.")
            return

        cur.executemany(
            """INSERT INTO aqi_metrics
                   (county_name, county_code, date, aqi, category, defining_parameter)
               VALUES (%s, %s, %s, %s, %s, %s)
               ON CONFLICT (county_code, date) DO UPDATE SET
                   county_name = EXCLUDED.county_name, aqi = EXCLUDED.aqi,
                   category = EXCLUDED.category,
                   defining_parameter = EXCLUDED.defining_parameter""",
            (
                (row.county_name, int(row.county_code), row.date, int(row.aqi),
                 row.category if hasattr(row, "category") and pd.notna(row.category)
                 else aqi_category(row.aqi),
                 None if pd.isna(row.defining_parameter) else row.defining_parameter)
                for row in aqi.itertuples()
            ),
        )

        county_pollutants = DATA_DIR / "airnow_county.parquet"
        if county_pollutants.exists():
            frame = pd.read_parquet(county_pollutants)
            entries = []
            for row in frame.to_dict("records"):
                for col in frame.columns:
                    if col.startswith("aqi_"):
                        value = row[col]
                        if pd.notna(value):
                            entries.append((int(row["county_code"]),
                                            pd.Timestamp(row["date"]).date(),
                                            col[4:], int(value)))
            cur.executemany(
                """INSERT INTO pollutant_daily (county_code, date, pollutant, aqi)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (county_code, date, pollutant) DO UPDATE SET aqi = EXCLUDED.aqi""",
                entries,
            )

        sites_path = DATA_DIR / "airnow_sites.parquet"
        if sites_path.exists():
            sites = pd.read_parquet(sites_path)
            cur.executemany(
                """INSERT INTO monitor_readings
                       (full_aqsid, date, pollutant, site, aqi, lat, lon, county_code)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (full_aqsid, date, pollutant) DO UPDATE SET
                       aqi = EXCLUDED.aqi, site = EXCLUDED.site,
                       lat = EXCLUDED.lat, lon = EXCLUDED.lon""",
                (
                    (r.full_aqsid, pd.Timestamp(r.date).date(), r.pollutant, r.site,
                     int(r.aqi), float(r.lat), float(r.lon), int(r.county_code))
                    for r in sites.itertuples()
                ),
            )
    print(f"Imported {len(aqi)} daily AQI rows, {len(counties)} counties, and {len(zips)} ZIPs.")


if __name__ == "__main__":
    main()
