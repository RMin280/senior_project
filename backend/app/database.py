"""PostgreSQL access for stored and realtime air-quality data."""
import atexit
from datetime import date, datetime, time, timedelta, timezone

import pandas as pd
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from config import aqi_category

from .aqi import CENTRAL, daily_aqi, local_day, pollutant_name

# aqi_metrics holds one AQI per county per day: EPA/AirNow monitor values through
# Nov 2026, then the daily AQI computed from Google's hourly readings
# (sync_google_air_quality.py, app.aqi.daily_aqi). Google owns the days from LIVE_SINCE
# on and may rewrite them; on earlier days it only fills days the monitors missed.
LIVE_SINCE = date(2026, 12, 3)
MIN_DAY_HOURS = 18  # EPA's 75% completeness rule; only today may be partial
WEATHER_DAYS = 90  # weather loaded for the forecasts: their 60-day lookback, plus slack


def central_today():
    """Today's Texas (Central) calendar day: the one clock the API and the data agree on."""
    return local_day(datetime.now(timezone.utc))


def history_bounds(start=None, end=None):
    """SQL bounds for history(): a missing start is 365 days before `end`. With neither
    given, both are None and the query falls back to the county's newest day."""
    return (start or (end - timedelta(days=365) if end else None)), end


def history_body(code, rows, start=None, end=None):
    end_day = end or (rows[-1]["date"] if rows else central_today())
    start_day = start or end_day - timedelta(days=365)
    return {
        "county_code": code,
        "start": start_day.strftime("%Y-%m-%d"),
        "end": end_day.strftime("%Y-%m-%d"),
        "points": [
            {"date": row["date"].strftime("%Y-%m-%d"), "aqi": int(row["aqi"]),
             "category": aqi_category(row["aqi"]),
             "driver": pollutant_name(row["driver"])}
            for row in rows
        ],
    }


def pollutant_body(code, monitors, estimated, days, today):
    """Merge monitor rows and Google daily estimates into per-pollutant series of the last
    `days` days. A monitor value wins only for its own pollutant and day; Google days
    before `today` need MIN_DAY_HOURS hours."""
    estimated = {d: v for d, v in estimated.items()
                 if d >= today or v["hours"] >= MIN_DAY_HOURS}
    by_name = {}
    for row in monitors:
        by_name.setdefault(row["pollutant"], {})[row["date"]] = int(row["aqi"])
    measured = {(row["date"], row["pollutant"]) for row in monitors}
    for day, found in estimated.items():
        for name, aqi in found["pollutants"].items():
            by_name.setdefault(name, {}).setdefault(day, aqi)
    newest = max((d for points in by_name.values() for d in points), default=None)
    series, latest, google_days = {}, {}, set()
    for name, points in by_name.items():
        kept = [(d, aqi) for d, aqi in sorted(points.items()) if (newest - d).days < days]
        google_days |= {d for d, _ in kept if (d, name) not in measured}
        if kept:
            series[name] = [{"date": d.strftime("%Y-%m-%d"), "aqi": aqi} for d, aqi in kept]
            latest[name] = series[name][-1]
    measured_days = {d for d, _ in measured}
    return {
        "county_code": code,
        "pollutants": series,
        "latest": latest,
        # The first returned day estimated from Google rather than measured by monitors
        "estimated_from": (min(google_days).strftime("%Y-%m-%d")
                           if google_days else None),
        # The pollutant setting the newest day's AQI, when that day is Google's
        "main": (estimated[newest]["main"]
                 if newest in estimated and newest not in measured_days else None),
    }


def map_body(rows):
    if not rows:
        return None
    latest = max(row["date"] for row in rows)
    return {
        "date": latest.strftime("%Y-%m-%d"),
        "sites": [
            {
                "site": row.get("site") or f'{row.get("county_name") or "Unknown"} County',
                "lat": round(float(row["lat"]), 4),
                "lon": round(float(row["lon"]), 4),
                "aqi": int(row["aqi"]),
                "pollutant": pollutant_name(
                    row.get("dominant_pollutant") or row.get("pollutant") or ""),
                "county_code": int(row["county_code"]),
                # Each site's own day: up to 2 days older than "date"
                "date": row["date"].strftime("%Y-%m-%d"),
            }
            for row in rows
        ]
    }


class AirQualityDatabase:
    def __init__(self, database_url):
        if not database_url:
            raise RuntimeError("DATABASE_URL is required for the air-quality API")
        # Reuse connections: a new TLS connection to Supabase costs ~220ms, more
        # than most queries. Opened on first use, so tests can stub connect().
        self.pool = ConnectionPool(
            database_url,
            open=False,

            min_size=1,
            max_size=8,
            kwargs={"row_factory": dict_row, "sslmode": "require", "connect_timeout": 10,
                    "autocommit": True, "keepalives": 1, "keepalives_idle": 30},
            max_idle=120,
            max_lifetime=600,
        )
        # Close before shutdown; the pool can't join its threads once Python is finalizing
        atexit.register(self.pool.close)

    def connect(self):
        self.pool.open()  # no-op once open
        return self.pool.connection()

    def load_daily(self):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT county_code, date, aqi, defining_parameter, category
                   FROM aqi_metrics ORDER BY county_code, date"""
            )
            rows = cur.fetchall()
        frame = pd.DataFrame(rows, columns=[
            "county_code", "date", "aqi", "defining_parameter", "category",
        ])
        frame["date"] = pd.to_datetime(frame["date"])
        return frame

    def load_weather(self):
        """Recent weather only: it's read just by the forecasts, which look back
        predict.HISTORY_DAYS (60) days. Loading every day since 2015 made a cold start
        about 2.4 s slower (load + feature merge) for identical forecasts."""
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT county_code, "time" AS date, temperature_2m_max,
                          temperature_2m_min, precipitation_sum, wind_speed_10m_max,
                          wind_direction_10m_dominant, relative_humidity_2m_mean
                   FROM weather_metrics WHERE "time" >= %s
                   ORDER BY county_code, date""",
                (central_today() - timedelta(days=WEATHER_DAYS),),
            )
            rows = cur.fetchall()
        frame = pd.DataFrame(rows, columns=[
            "county_code", "date", "temperature_2m_max", "temperature_2m_min",
            "precipitation_sum", "wind_speed_10m_max", "wind_direction_10m_dominant",
            "relative_humidity_2m_mean",
        ])
        frame["date"] = pd.to_datetime(frame["date"])
        return frame

    def load_counties(self):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                'SELECT county_code, county_name, lat, "long" AS lon FROM "Counties"'
            )
            return pd.DataFrame(cur.fetchall())

    def history(self, code, start=None, end=None):
        """Daily AQI from `start` to `end` (dates); defaults to the 365 days before `end`,
        or before the county's newest day."""
        lo, hi = history_bounds(start, end)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """WITH days AS (
                       SELECT date, aqi, defining_parameter AS driver
                       FROM aqi_metrics WHERE county_code = %s
                   )
                   SELECT date, aqi, driver FROM days
                   WHERE date >= COALESCE(%s::date, (SELECT MAX(date) FROM days) - 365)
                     AND date <= COALESCE(%s::date, (SELECT MAX(date) FROM days))
                   ORDER BY date""",
                (code, lo, hi),
            )
            rows = cur.fetchall()
        return history_body(code, rows, start, end)

    def pollutant_history(self, code, days):
        """Daily AQI per pollutant for the last `days` days: the county's EPA monitors
        (AirNow) where it has them, and estimates from Google's hourly readings
        (app.aqi.daily_aqi) for every other day."""
        today = central_today()
        # From 8 hours before the window's first Central day, so its 8-hour ozone windows
        # are complete
        since = (datetime.combine(today - timedelta(days=days - 1), time.min, CENTRAL)
                 - timedelta(hours=8))
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT date, pollutant, aqi
                   FROM pollutant_daily
                   WHERE county_code = %s
                     AND date > (SELECT MAX(date) FROM pollutant_daily
                                 WHERE county_code = %s) - %s::integer
                   ORDER BY date, pollutant""",
                (code, code, days),
            )
            monitors = cur.fetchall()
            # Only {code: value} per hour (CO in ppm, as EPA's bands): ~50KB instead of
            # ~530KB of Google's JSON, which costs ~100ms more on a connection that's
            # been idle a few seconds (TCP slow start).
            cur.execute(
                """SELECT observed_at, aqi, dominant_pollutant,
                          (SELECT jsonb_object_agg(p->>'code', CASE
                                  WHEN p->>'code' = 'co'
                                       AND p#>>'{concentration,units}' = 'PARTS_PER_BILLION'
                                  THEN to_jsonb((p#>>'{concentration,value}')::float8 / 1000)
                                  ELSE p#>'{concentration,value}' END)
                           FROM jsonb_array_elements(pollutants) p
                           WHERE p#>'{concentration,value}' IS NOT NULL) AS concentrations
                   FROM google_realtime_readings
                   WHERE county_code = %s
                     AND observed_at >= %s
                   ORDER BY observed_at""",
                (code, since),
            )
            estimated = daily_aqi(cur.fetchall())
        return pollutant_body(code, monitors, estimated, days, today)


    def map_points(self):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT DISTINCT ON (c.county_code)
                           c.county_name, c.lat, c."long" AS lon, d.date,
                           d.aqi, d.defining_parameter AS dominant_pollutant, c.county_code
                   FROM aqi_metrics d
                   JOIN "Counties" c USING (county_code)
                   WHERE d.date >= %s
                   ORDER BY c.county_code, d.date DESC""",
                (central_today() - timedelta(days=2),),
            )
            rows = cur.fetchall()
            if not rows:
                cur.execute(
                    """SELECT DISTINCT ON (m.full_aqsid)
                               m.site, m.lat, m.lon, m.date, m.aqi, m.pollutant,
                               m.county_code, c.county_name
                       FROM monitor_readings m
                       LEFT JOIN "Counties" c USING (county_code)
                       ORDER BY m.full_aqsid, m.date DESC, m.aqi DESC"""
                )
                rows = cur.fetchall()
        return map_body(rows)

    def recent_county_days(self, first_day):
        """(county_code, date) for every row from `first_day` on, and the newest day."""
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT county_code, date FROM aqi_metrics WHERE date >= %s",
                        (first_day,))
            pairs = [(int(r["county_code"]), r["date"]) for r in cur.fetchall()]
            if pairs:
                return pairs, max(d for _, d in pairs)
            cur.execute("SELECT MAX(date) AS newest FROM aqi_metrics")
            row = cur.fetchone()
        return pairs, row["newest"] if row else None

    def zip(self, zip_code):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT zip, county_code, county_name, lat, lon
                   FROM zip_counties WHERE zip = %s""",
                (zip_code,),
            )
            return cur.fetchone()

    def latest_reading_times(self):
        """{county_code: newest stored Google hour}."""
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("""SELECT county_code, MAX(observed_at) AS latest
                           FROM google_realtime_readings GROUP BY county_code""")
            return {int(r["county_code"]): r["latest"] for r in cur.fetchall()}

    def save_hours(self, readings):
        """Insert Google hourly readings; a re-fetched hour replaces the stored one."""
        if not readings:
            return
        Jsonb = psycopg.types.json.Jsonb
        with self.connect() as conn, conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO google_realtime_readings
                       (county_code, observed_at, aqi, category, dominant_pollutant,
                        indexes, pollutants)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (county_code, observed_at) DO UPDATE SET
                       aqi = EXCLUDED.aqi,
                       category = EXCLUDED.category,
                       dominant_pollutant = EXCLUDED.dominant_pollutant,
                       indexes = EXCLUDED.indexes,
                       pollutants = EXCLUDED.pollutants""",
                [(r["county_code"], r["observed_at"], r["aqi"], r["category"],
                  r["dominant_pollutant"], Jsonb(r["indexes"]), Jsonb(r["pollutants"]))
                 for r in readings],
            )

    def hours_from(self, first_day):
        """Every stored Google hour from 8 hours before `first_day` (Central) on, by county."""
        start = datetime.combine(first_day, datetime.min.time(), CENTRAL) - timedelta(hours=8)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT county_code, observed_at, aqi, dominant_pollutant, pollutants
                   FROM google_realtime_readings
                   WHERE observed_at >= %s ORDER BY county_code, observed_at""",
                (start,),
            )
            by_county = {}
            for row in cur.fetchall():
                by_county.setdefault(int(row["county_code"]), []).append(row)
            return by_county

    def save_daily(self, days):
        """Write daily AQI rows (county_code, date, aqi, main pollutant). Days from
        LIVE_SINCE on are replaced; earlier days are only added where none exists, so
        monitor values are never overwritten."""
        if not days:
            return
        with self.connect() as conn, conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO aqi_metrics
                       (county_name, county_code, date, aqi, category, defining_parameter)
                   SELECT c.county_name, c.county_code, %s, %s, %s, %s
                   FROM "Counties" c WHERE c.county_code = %s
                   ON CONFLICT (county_code, date) DO UPDATE SET
                       aqi = EXCLUDED.aqi,
                       category = EXCLUDED.category,
                       defining_parameter = EXCLUDED.defining_parameter
                   WHERE EXCLUDED.date >= %s""",
                [(day, aqi, aqi_category(aqi), main, code, LIVE_SINCE)
                 for code, day, aqi, main in days],
            )

    def save_weather(self, frame):
        """Upsert daily weather rows (county_code, date and config.WEATHER_VARS)."""
        if frame.empty:
            return
        cols = ["temperature_2m_max", "temperature_2m_min", "precipitation_sum",
                "wind_speed_10m_max", "wind_direction_10m_dominant",
                "relative_humidity_2m_mean"]
        updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols)
        rows = [
            (int(r.county_code), r.date, *[None if pd.isna(getattr(r, c)) else (
                int(round(getattr(r, c))) if c in ("wind_direction_10m_dominant",
                                                   "relative_humidity_2m_mean")
                else float(getattr(r, c))) for c in cols])
            for r in frame.itertuples(index=False)
        ]
        with self.connect() as conn, conn.cursor() as cur:
            cur.executemany(
                f"""INSERT INTO weather_metrics (county_code, "time", {", ".join(cols)})
                    VALUES (%s, %s, {", ".join(["%s"] * len(cols))})
                    ON CONFLICT (county_code, "time") DO UPDATE SET {updates}""",
                rows,
            )
