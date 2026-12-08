from datetime import date

import pandas as pd

from app.database import AirQualityDatabase


class FakeCursor:
    def __init__(self, queries):
        self.queries = queries

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params=()):
        self.queries.append(query)

    def executemany(self, query, rows):
        assert rows
        self.queries.append(query)

    def fetchall(self):
        return []

    def fetchone(self):
        if "RETURNING county_code" in self.queries[-1]:
            return (1,)
        return None


class FakeConnection:
    def __init__(self, queries):
        self.queries = queries

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def cursor(self):
        return FakeCursor(self.queries)


def test_database_queries_match_existing_schema_tables():
    queries = []
    database = AirQualityDatabase("postgresql://unused")
    database.connect = lambda: FakeConnection(queries)

    database.load_daily()
    database.load_weather()
    database.load_counties()
    database._county_rows()
    database.history(1)
    database.pollutant_history(1, 7)
    database.map_points()
    database.zip("12345")
    database.latest_reading_times()
    database.hours_from(date(2026, 12, 3))
    database.save_hours([{
        "county_code": 1,
        "observed_at": "2026-12-03T00:00:00Z",
        "aqi": 20,
        "category": "Good",
        "dominant_pollutant": "PM2.5",
        "indexes": [],
        "pollutants": [],
    }])
    database.save_daily([(1, date(2026, 12, 3), 20, "PM2.5")])
    database.save_weather(pd.DataFrame([{
        "county_code": 1, "date": date(2026, 12, 4), "temperature_2m_max": 20.0,
        "temperature_2m_min": 10.0, "precipitation_sum": 0.0, "wind_speed_10m_max": 12.0,
        "wind_direction_10m_dominant": 181.6, "relative_humidity_2m_mean": None}]))
    # Nothing to write: no query
    database.save_hours([])
    database.save_daily([])
    database.save_weather(pd.DataFrame())

    sql = "\n".join(queries)
    assert "FROM aqi_metrics" in sql
    assert "FROM weather_metrics" in sql and '"time" AS date' in sql
    assert 'FROM "Counties"' in sql and '"long" AS lon' in sql
    assert "FROM zip_counties" in sql
    assert "FROM pollutant_daily" in sql
    assert "FROM monitor_readings" in sql
    assert "FROM google_realtime_readings" in sql
    assert "INSERT INTO aqi_metrics" in sql
    assert "WHERE EXCLUDED.date >=" in sql  # monitor days are never overwritten
    assert "INSERT INTO google_realtime_readings" in sql
    assert 'INSERT INTO weather_metrics (county_code, "time"' in sql
    assert "FROM daily_air_quality" not in sql
