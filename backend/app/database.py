"""PostgreSQL access for stored and realtime air-quality data."""
import atexit
from datetime import date, datetime

import pandas as pd
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from config import aqi_category

from .aqi import daily_pollutant_aqi, pollutant_name

# Google's readings are hourly. A day's value is the average of that day's hours, by
# Texas (Central) time, so one dusty hour doesn't stand in for the whole day and the
# day doesn't roll over at 6pm (UTC midnight). El Paso's hour off doesn't matter here.
LOCAL_DAY = "(observed_at AT TIME ZONE 'America/Chicago')::date"
DAILY_FROM_HOURLY = f"""{LOCAL_DAY} AS date,
           ROUND(AVG(aqi))::int AS aqi,
           mode() WITHIN GROUP (ORDER BY dominant_pollutant) AS dominant_pollutant"""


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
            kwargs={"row_factory": dict_row, "sslmode": "require", "connect_timeout": 10},
            # The pooler can drop idle connections; check before handing one out
            check=ConnectionPool.check_connection,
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
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT county_code, "time" AS date, temperature_2m_max,
                          temperature_2m_min, precipitation_sum, wind_speed_10m_max,
                          wind_direction_10m_dominant, relative_humidity_2m_mean
                   FROM weather_metrics ORDER BY county_code, date"""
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

    def _county_rows(self, code=None):
        where = "WHERE c.county_code = %s" if code is not None else ""
        params = (code,) if code is not None else ()
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                f"""SELECT c.county_code, c.county_name, c.lat, c."long" AS lon,
                       CASE WHEN r.date IS NOT NULL AND (d.date IS NULL OR r.date >= d.date)
                            THEN r.date ELSE d.date END AS latest_date,
                       CASE WHEN r.date IS NOT NULL AND (d.date IS NULL OR r.date >= d.date)
                            THEN r.aqi ELSE d.aqi END AS latest_aqi,
                           (r.date IS NOT NULL OR d.date >= CURRENT_DATE - 60)
                               AS has_forecast
                    FROM "Counties" c
                    LEFT JOIN LATERAL (
                        SELECT {DAILY_FROM_HOURLY}
                        FROM google_realtime_readings
                        WHERE county_code = c.county_code
                          AND observed_at >= NOW() - INTERVAL '36 hours'
                        GROUP BY 1 ORDER BY 1 DESC LIMIT 1
                    ) r ON TRUE
                    LEFT JOIN LATERAL (
                        SELECT date, aqi
                        FROM aqi_metrics
                        WHERE county_code = c.county_code
                        ORDER BY date DESC LIMIT 1
                    ) d ON TRUE
                    {where}
                    ORDER BY c.county_code""",
                params,
            )
            rows = cur.fetchall()
        return rows

    @staticmethod
    def _county_dict(row):
        latest_date = row["latest_date"]
        if isinstance(latest_date, (date, datetime)):
            latest_date = latest_date.strftime("%Y-%m-%d")
        return {
            "county_code": int(row["county_code"]),
            "county_name": row["county_name"],
            "lat": round(float(row["lat"]), 4),
            "lon": round(float(row["lon"]), 4),
            "latest_date": latest_date,
            "latest_aqi": int(row["latest_aqi"]) if row["latest_aqi"] is not None else None,
            "latest_category": (aqi_category(row["latest_aqi"])
                                if row["latest_aqi"] is not None else None),
            "has_forecast": bool(row["has_forecast"]),
        }

    def list_counties(self):
        return [self._county_dict(row) for row in self._county_rows()]

    def county(self, code):
        rows = self._county_rows(code)
        return self._county_dict(rows[0]) if rows else None

    def has_county(self, code):
        return bool(self._county_rows(code))

    def history(self, code, start=None, end=None):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                f"""WITH readings AS (
                       SELECT date, aqi, defining_parameter AS driver,
                              FALSE AS is_realtime, NULL::timestamptz AS observed_at
                       FROM aqi_metrics WHERE county_code = %s
                       UNION ALL
                       SELECT {DAILY_FROM_HOURLY}, TRUE, MAX(observed_at)
                       FROM google_realtime_readings
                       WHERE county_code = %s
                       GROUP BY 1
                   ), deduplicated AS (
                       SELECT DISTINCT ON (date) date, aqi, driver
                       FROM readings
                       ORDER BY date, is_realtime DESC, observed_at DESC NULLS LAST
                   )
                   SELECT date, aqi, driver FROM deduplicated
                   WHERE date >= COALESCE(%s::date, (SELECT MAX(date) FROM deduplicated) - 365)
                     AND date <= COALESCE(%s::date, (SELECT MAX(date) FROM deduplicated))
                   ORDER BY date""",
                (code, code, start, end),
            )
            rows = cur.fetchall()
        last_day = rows[-1]["date"] if rows else None
        end_day = pd.Timestamp(end).date() if end else last_day
        if end_day is None:
            end_day = date.today()
        start_day = pd.Timestamp(start).date() if start else end_day - pd.Timedelta(days=365)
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

    def pollutant_history(self, code, days):
        """Daily AQI per pollutant for the last `days` days: the county's EPA monitors
        (AirNow) where it has them, and estimates from Google's hourly readings for every
        county, which take over on the days they cover."""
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
            cur.execute(
                f"""SELECT {LOCAL_DAY} AS date, aqi, dominant_pollutant, pollutants
                    FROM google_realtime_readings
                    WHERE county_code = %s
                      AND observed_at >= NOW() - make_interval(days => %s)
                    ORDER BY observed_at""",
                (code, days),
            )
            estimated = daily_pollutant_aqi(cur.fetchall())

        by_name = {}
        for row in monitors:
            by_name.setdefault(row["pollutant"], {})[row["date"]] = int(row["aqi"])
        for day, found in estimated.items():
            for name, aqi in found["aqi"].items():
                by_name.setdefault(name, {})[day] = aqi
        newest = max((d for points in by_name.values() for d in points), default=None)
        series, latest = {}, {}
        for name, points in by_name.items():
            kept = [{"date": d.strftime("%Y-%m-%d"), "aqi": aqi}
                    for d, aqi in sorted(points.items())
                    if (newest - d).days < days]
            if kept:
                series[name] = kept
                latest[name] = kept[-1]
        return {
            "county_code": code,
            "pollutants": series,
            "latest": latest,
            # The first day estimated from Google rather than measured by monitors
            "estimated_from": (min(estimated).strftime("%Y-%m-%d")
                               if estimated else None),
            # The pollutant setting the newest day's AQI, when that day is Google's
            "main": estimated[newest]["main"] if newest in estimated else None,
        }

    def map_points(self):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                f"""SELECT DISTINCT ON (c.county_code)
                           c.county_name, c.lat, c."long" AS lon, r.date,
                           r.aqi, r.dominant_pollutant, c.county_code
                   FROM (
                       SELECT county_code, {DAILY_FROM_HOURLY}
                       FROM google_realtime_readings
                       WHERE observed_at >= NOW() - INTERVAL '36 hours'
                       GROUP BY county_code, 2
                   ) r
                   JOIN "Counties" c USING (county_code)
                   ORDER BY c.county_code, r.date DESC"""
            )
            rows = cur.fetchall()
            if not rows:
                cur.execute(
                    """SELECT DISTINCT ON (m.full_aqsid)
                               m.site, m.lat, m.lon, m.date, m.aqi, m.pollutant,
                               m.county_code
                       FROM monitor_readings m
                       ORDER BY m.full_aqsid, m.date DESC, m.aqi DESC"""
                )
                rows = cur.fetchall()
        if not rows:
            return None
        latest = max(row["date"] for row in rows)
        return {
            "date": latest.strftime("%Y-%m-%d"),
            "sites": [
                {
                    "site": row.get("site") or f'{row["county_name"]} County',
                    "lat": round(float(row["lat"]), 4),
                    "lon": round(float(row["lon"]), 4),
                    "aqi": int(row["aqi"]),
                    "pollutant": pollutant_name(
                        row.get("dominant_pollutant") or row.get("pollutant") or ""),
                    "county_code": int(row["county_code"]),
                }
                for row in rows
            ]
        }

    def zip(self, zip_code):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT zip, county_code, county_name, lat, lon
                   FROM zip_counties WHERE zip = %s""",
                (zip_code,),
            )
            return cur.fetchone()

    def insert_realtime_if_new(self, reading):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                'SELECT county_code FROM "Counties" WHERE county_code = %s FOR UPDATE',
                (reading["county_code"],),
            )
            cur.execute(
                """INSERT INTO google_realtime_readings
                       (county_code, observed_at, aqi, category, dominant_pollutant,
                        indexes, pollutants)
                   SELECT %s, %s, %s, %s, %s, %s, %s
                   WHERE NOT EXISTS (
                       SELECT 1 FROM google_realtime_readings
                       WHERE county_code = %s AND observed_at >= %s
                   )
                   ON CONFLICT (county_code, observed_at) DO NOTHING
                   RETURNING county_code""",
                (
                    reading["county_code"], reading["observed_at"], reading["aqi"],
                    reading["category"], reading["dominant_pollutant"],
                    psycopg.types.json.Jsonb(reading["indexes"]),
                    psycopg.types.json.Jsonb(reading["pollutants"]),
                    reading["county_code"], reading["observed_at"],
                ),
            )
            inserted = cur.fetchone() is not None
            if not inserted:
                return False

            # Today's daily row (what the forecast model reads) is the average of today's
            # hours so far, not the latest hour. Past days are left alone.
            cur.execute(
                f"""INSERT INTO aqi_metrics
                       (county_name, county_code, date, aqi, category, defining_parameter)
                   SELECT c.county_name, c.county_code, d.date, d.aqi,
                          CASE WHEN d.aqi <= 50 THEN 'Good'
                               WHEN d.aqi <= 100 THEN 'Moderate'
                               WHEN d.aqi <= 150 THEN 'Unhealthy for Sensitive Groups'
                               WHEN d.aqi <= 200 THEN 'Unhealthy'
                               WHEN d.aqi <= 300 THEN 'Very Unhealthy'
                               ELSE 'Hazardous' END,
                          d.dominant_pollutant
                   FROM "Counties" c
                   CROSS JOIN LATERAL (
                       SELECT {DAILY_FROM_HOURLY}
                       FROM google_realtime_readings
                       WHERE county_code = c.county_code
                         AND {LOCAL_DAY} = (%s::timestamptz AT TIME ZONE 'America/Chicago')::date
                       GROUP BY 1
                   ) d
                   WHERE c.county_code = %s
                     AND d.date >= (NOW() AT TIME ZONE 'America/Chicago')::date
                   ON CONFLICT (county_code, date) DO UPDATE SET
                       county_name = EXCLUDED.county_name,
                       aqi = EXCLUDED.aqi,
                       category = EXCLUDED.category,
                       defining_parameter = EXCLUDED.defining_parameter
                   WHERE EXCLUDED.date >= (NOW() AT TIME ZONE 'America/Chicago')::date""",
                (reading["observed_at"], reading["county_code"]),
            )
            return True
