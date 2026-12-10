"""Fetch Google Air Quality hourly readings for every Texas county and update the daily AQI.

One `history:lookup` call per county returns every hour since the last stored one (up to
168 hours a page, 30 days back), so a run costs about one call per county however long
it has been since the last run. Google bills each call (each history page) as one event,
and the free tier is 10,000 a month: 254 counties once a day is about 7,600 a month.
Google's history lags about 3 hours behind real time.

To stay free, a county is skipped if its newest stored hour is under 20 hours old
(`--min-gap`), and a run stops after 300 calls (`--max-calls`); the rest catch up next
run. So running it by mistake many times a day costs nothing extra.

Each run then recomputes the daily AQI (app.aqi.daily_aqi, EPA's daily method) for every
day that got new hours (and the day before, whose last 8-hour windows end in them) and
writes it to aqi_metrics, which the forecast model reads. Past days that still have fewer
than MIN_DAY_HOURS hours are deleted, so a partial row written while the day was "today"
never stays behind. Today's partial row is kept, but the API doesn't forecast from it.

    python sync_google_air_quality.py               # catch up since the last run
    python sync_google_air_quality.py --hours 720   # backfill the last 30 days
    python sync_google_air_quality.py --min-gap 4   # fresher data (one extra run, ~254 calls)
"""
import argparse
import math
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / "backend" / ".env")
sys.path.insert(0, str(ROOT / "model" / "src"))
from config import aqi_category  # noqa: E402
from app.aqi import daily_aqi, local_day, pollutant_name  # noqa: E402
from app.database import LIVE_SINCE, MIN_DAY_HOURS  # noqa: E402  (one source of truth)

GOOGLE_URL = "https://airquality.googleapis.com/v1/history:lookup"
MAX_HOURS = 720   # Google keeps 30 days of history
PAGE_SIZE = 168   # the most hours Google returns per page (each page is billed)
MIN_GAP_HOURS = 20  # skip counties fetched more recently (history lags ~3 h anyway)
MAX_CALLS_PER_RUN = 300  # hard stop, so no run can eat the 10,000 free calls a month


def parse_response(county_code, response):
    """One hour of Google data (a history `hoursInfo` item or a currentConditions reply)."""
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


def hours_to_fetch(last, now, forced=None, min_gap=MIN_GAP_HOURS):
    """How many hours to ask Google for: everything since `last`, at most 30 days;
    0 when the last stored hour is less than `min_gap` hours old."""
    if forced:
        return min(forced, MAX_HOURS)
    if last is None:
        return MAX_HOURS
    gap = (now - last).total_seconds() / 3600
    return 0 if gap < min_gap else min(math.ceil(gap), MAX_HOURS)


def _post(session, api_key, body):
    for attempt in range(5):
        response = session.post(GOOGLE_URL, params={"key": api_key}, json=body, timeout=60)
        if response.status_code in (429, 500, 502, 503, 504):
            time.sleep(5 * (attempt + 1))
            continue
        response.raise_for_status()
        return response.json()
    response.raise_for_status()


def fetch_hours(session, api_key, lat, lon, hours):
    """All hourly records for the last `hours` hours at one point, and the calls it took."""
    body = {
        "hours": hours,
        "pageSize": PAGE_SIZE,
        "location": {"latitude": float(lat), "longitude": float(lon)},
        "universalAqi": True,
        "extraComputations": ["LOCAL_AQI", "POLLUTANT_CONCENTRATION"],
    }
    found, calls = [], 0
    while True:
        page = _post(session, api_key, body)
        calls += 1
        found += page.get("hoursInfo", [])
        token = page.get("nextPageToken")
        if not token:
            return found, calls
        body["pageToken"] = token


def daily_rows(hours_by_county, first_day, today):
    """(county_code, date, aqi, main pollutant) for every day from `first_day` on that
    has enough hours (MIN_DAY_HOURS); today, still in progress, may be partial."""
    rows = []
    for code, hours in hours_by_county.items():
        for day, value in daily_aqi(hours).items():
            if day >= first_day and (day >= today or value["hours"] >= MIN_DAY_HOURS):
                rows.append((code, day, value["aqi"], value["main"]))
    return rows


def incomplete_days(hours_by_county, first_day, today):
    """(county_code, date) for past days from `first_day` on that still have fewer than
    MIN_DAY_HOURS hours. An earlier run may have stored them while they were "today"
    (partial); they must not stay behind as if they were complete days (A1)."""
    return [(code, day)
            for code, hours in hours_by_county.items()
            for day, value in daily_aqi(hours).items()
            if first_day <= day < today and value["hours"] < MIN_DAY_HOURS]


def delete_daily(database, days):
    """Delete the stored daily AQI for these (county_code, date) pairs. Only Google-owned
    days (LIVE_SINCE on) are touched: before that the row may be a monitor value."""
    days = [(int(code), day) for code, day in days if day >= LIVE_SINCE]
    if not days:
        return 0
    with database.connect() as conn, conn.cursor() as cur:
        cur.executemany("DELETE FROM aqi_metrics WHERE county_code = %s AND date = %s", days)
    return len(days)


def update_daily(database, first_day):
    """Recompute and save every day from `first_day` on, and delete past days that are
    still incomplete. Starts a day early: that day's last 8-hour ozone/CO windows start
    in the evening and end in `first_day`'s first hours (EPA start-hour labeling)."""
    today = local_day(datetime.now(timezone.utc))
    first_day = first_day - timedelta(days=1)
    hours = database.hours_from(first_day)
    rows = daily_rows(hours, first_day, today)
    database.save_daily(rows)
    delete_daily(database, incomplete_days(hours, first_day, today))
    return len(rows)


def sync(forced_hours=None, min_gap=MIN_GAP_HOURS, max_calls=MAX_CALLS_PER_RUN):
    api_key = os.environ.get("GOOGLE_AIR_QUALITY_API_KEY")
    database_url = os.environ.get("DATABASE_URL")
    if not api_key:
        raise RuntimeError("Set GOOGLE_AIR_QUALITY_API_KEY before running the realtime sync")
    if not database_url:
        raise RuntimeError("Set DATABASE_URL before running the realtime sync")

    from app.database import AirQualityDatabase

    database = AirQualityDatabase(database_url)
    counties = database.load_counties()
    latest = database.latest_reading_times()
    now = datetime.now(timezone.utc)
    saved, calls, first_new, stopped = 0, 0, None, 0
    with requests.Session() as session:
        for row in counties.itertuples(index=False):
            hours = hours_to_fetch(latest.get(int(row.county_code)), now, forced_hours, min_gap)
            if not hours:
                continue
            if calls + math.ceil(hours / PAGE_SIZE) > max_calls:
                stopped += 1
                continue
            found, used = fetch_hours(session, api_key, row.lat, row.lon, hours)
            calls += used
            readings = [parse_response(row.county_code, hour) for hour in found
                        if any(i.get("aqi") is not None for i in hour.get("indexes", []))]
            database.save_hours(readings)
            saved += len(readings)
            if readings:
                oldest = min(r["observed_at"] for r in readings)
                first_new = oldest if first_new is None else min(first_new, oldest)
    days = update_daily(database, local_day(first_new)) if first_new else 0
    print(f"{calls} Google calls; saved {saved} hourly readings; "
          f"updated {days} county-days for {len(counties)} counties.")
    if stopped:
        print(f"Stopped at the {max_calls}-call limit: {stopped} counties left for next run.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--hours", type=int, help="fetch this many past hours (max 720)")
    parser.add_argument("--min-gap", type=float, default=MIN_GAP_HOURS,
                        help="skip counties with an hour stored more recently than this")
    parser.add_argument("--max-calls", type=int, default=MAX_CALLS_PER_RUN,
                        help="stop after this many Google calls")
    args = parser.parse_args()
    sync(args.hours, args.min_gap, args.max_calls)
