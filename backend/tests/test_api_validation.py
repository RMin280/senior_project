"""Input validation, error shapes and the DB-path helpers (ISSUES.md H1-H3, M1-M4, L1-L3,
L5, P1). The DB code is tested through its pure helpers and a fake cursor."""
from datetime import date, datetime, timedelta, timezone

import pytest

import app as api
from app import database as db
from app.database import (AirQualityDatabase, history_body, history_bounds, map_body,
                          pollutant_body)


class Cursor:
    """Records (sql, params); returns the queued results in order."""

    def __init__(self, log, results):
        self.log, self.results = log, results

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql, params=()):
        self.log.append((sql, params))

    def fetchall(self):
        return self.results.pop(0) if self.results else []

    def fetchone(self):
        rows = self.fetchall()
        return rows[0] if rows else None


class Conn(Cursor):
    def cursor(self):
        return Cursor(self.log, self.results)


def fake_db(*results):
    log = []
    database = AirQualityDatabase("postgresql://unused")
    database.connect = lambda: Conn(log, list(results))
    return database, log


@pytest.fixture()
def store(app):
    return app.extensions["store"]


# ---------- H2: history dates ----------
@pytest.mark.parametrize("query", ["start=nat", "end=NaT", "start=2025-01-01T00:00Z",
                                   "start=2025-01-01T00:00Z&end=2025-02-01",
                                   "start=2025-13-45", "end=abc"])
def test_history_bad_dates_are_400_json(client, query):
    r = client.get(f"/api/counties/113/history?{query}")
    assert r.status_code == 400
    assert "error" in r.get_json()


def test_history_empty_param_is_missing(client):
    r = client.get("/api/counties/113/history?start=2025-12-01&end=")
    assert r.status_code == 200
    data = r.get_json()
    assert data["start"] == "2025-12-01" and data["end"] == "2025-12-31"


def test_history_passes_dates_not_strings(client, store, monkeypatch):
    seen = {}
    monkeypatch.setattr(store, "history", lambda code, s, e: seen.update(s=s, e=e) or {})
    client.get("/api/counties/113/history?start=2025-06-01&end=2025-06-10")
    assert seen == {"s": date(2025, 6, 1), "e": date(2025, 6, 10)}


# ---------- P1: history range cap ----------
def test_history_range_is_capped(client):
    assert client.get("/api/counties/113/history?start=1900-01-01").status_code == 400
    assert client.get(
        "/api/counties/113/history?start=1990-01-01&end=2025-01-01").status_code == 400
    # The frontend's default fetch still works
    assert client.get("/api/counties/113/history?start=2015-01-01").status_code == 200


# ---------- H3: end without start ----------
def test_history_bounds_end_only():
    assert history_bounds(None, date(2026, 1, 1)) == (date(2025, 1, 1), date(2026, 1, 1))
    assert history_bounds(None, None) == (None, None)
    assert history_bounds(date(2025, 6, 1), None) == (date(2025, 6, 1), None)


def test_history_query_uses_end_minus_365():
    database, log = fake_db([{"date": date(2025, 12, 31), "aqi": 40, "driver": "pm25"}])
    out = database.history(113, None, date(2026, 1, 1))
    assert log[0][1] == (113, date(2025, 1, 1), date(2026, 1, 1))
    assert out["start"] == "2025-01-01" and out["end"] == "2026-01-01"
    assert out["points"] == [{"date": "2025-12-31", "aqi": 40, "category": "Good",
                              "driver": "PM2.5"}]


def test_history_body_defaults_to_newest_row():
    rows = [{"date": date(2025, 3, 1), "aqi": 60, "driver": "o3"}]
    out = history_body(1, rows)
    assert (out["start"], out["end"]) == ("2024-03-01", "2025-03-01")


# ---------- M1: Central-time clock ----------
def test_central_today_is_chicago():
    # 01:00 UTC on Dec 10 is still Dec 9 in Texas
    assert db.local_day(datetime(2026, 12, 10, 1, tzinfo=timezone.utc)) == date(2026, 12, 9)


# ---------- M2: predictions dates ----------
@pytest.mark.parametrize("query", ["start=abc", "end=foo", "start=nat",
                                   "start=2025-12-09&end=2025-12-01"])
def test_predictions_bad_dates_are_400(client, query):
    r = client.get(f"/api/models/predictions/113?{query}")
    assert r.status_code == 400 and "error" in r.get_json()


def test_predictions_valid_dates_unchanged(client):
    p = client.get("/api/models/predictions/113?start=2025-12-05&end=").get_json()
    assert p["dates"][0] == "2025-12-05" and len(p["dates"]) == 6


# ---------- M3 / M4: pollutant merge ----------
def g(hours, **pollutants):
    return {"hours": hours, "main": max(pollutants, key=pollutants.get),
            "aqi": max(pollutants.values()), "pollutants": pollutants}


TODAY = date(2026, 12, 9)


def test_partial_past_days_are_dropped_but_today_kept():
    estimated = {date(2026, 12, 7): g(3, **{"PM2.5": 74}),
                 date(2026, 12, 8): g(24, Ozone=30),
                 TODAY: g(5, Ozone=20)}
    out = pollutant_body(1, [], estimated, 7, TODAY)
    assert [p["date"] for p in out["pollutants"]["Ozone"]] == ["2026-12-08", "2026-12-09"]
    assert "PM2.5" not in out["pollutants"]
    assert out["main"] == "Ozone"


def test_monitor_pollutant_does_not_hide_other_google_pollutants():
    day = date(2026, 11, 30)
    monitors = [{"date": day, "pollutant": "PM2.5", "aqi": 50}]
    estimated = {day: g(24, **{"PM2.5": 70, "Ozone": 40})}
    out = pollutant_body(1, monitors, estimated, 7, TODAY)
    assert out["pollutants"]["PM2.5"] == [{"date": "2026-11-30", "aqi": 50}]  # monitor wins
    assert out["pollutants"]["Ozone"] == [{"date": "2026-11-30", "aqi": 40}]
    assert out["estimated_from"] == "2026-11-30"
    assert out["main"] is None  # the newest day has monitor data


def test_estimated_from_is_inside_the_window():
    estimated = {TODAY - timedelta(days=1): g(24, Ozone=30), TODAY: g(20, Ozone=25)}
    out = pollutant_body(1, [], estimated, 1, TODAY)
    assert out["pollutants"]["Ozone"] == [{"date": "2026-12-09", "aqi": 25}]
    assert out["estimated_from"] == "2026-12-09"


def test_pollutant_query_starts_at_window_first_central_day(monkeypatch):
    monkeypatch.setattr(db, "central_today", lambda: TODAY)
    database, log = fake_db([], [])
    database.pollutant_history(1, 7)
    since = log[1][1][1]
    assert since == datetime(2026, 12, 3, tzinfo=db.CENTRAL) - timedelta(hours=8)


# ---------- L1: pollutants county and days ----------
def test_pollutants_unknown_county_is_404(client):
    assert client.get("/api/counties/999/pollutants").status_code == 404


@pytest.mark.parametrize("days", ["0", "-5", "3651"])
def test_pollutants_days_out_of_range_is_400(client, days):
    assert client.get(f"/api/counties/113/pollutants?days={days}").status_code == 400


# ---------- L2: JSON errors ----------
@pytest.mark.parametrize("path", ["/api/nope", "/api/counties/abc", "/api/counties/-1"])
def test_unknown_routes_are_json_404(client, path):
    r = client.get(path)
    assert r.status_code == 404 and r.is_json and "error" in r.get_json()


def test_server_error_is_json(app, client, store, monkeypatch):
    monkeypatch.setitem(app.config, "PROPAGATE_EXCEPTIONS", False)
    monkeypatch.setattr(store, "rankings", lambda: 1 / 0)
    r = client.get("/api/rankings")
    assert r.status_code == 500
    assert r.get_json() == {"error": "internal server error"}


# ---------- L3: map points ----------
def test_map_points_carry_their_own_date():
    rows = [{"county_name": "Dallas", "lat": 32.8, "lon": -96.8, "date": date(2026, 12, 9),
             "aqi": 40, "dominant_pollutant": "pm25", "county_code": 113},
            {"county_name": "Harris", "lat": 29.8, "lon": -95.4, "date": date(2026, 12, 8),
             "aqi": 60, "dominant_pollutant": "o3", "county_code": 201}]
    out = map_body(rows)
    assert out["date"] == "2026-12-09"
    assert [s["date"] for s in out["sites"]] == ["2026-12-09", "2026-12-08"]
    assert out["sites"][0]["site"] == "Dallas County"


def test_map_fallback_with_null_site_does_not_raise(monkeypatch):
    monkeypatch.setattr(db, "central_today", lambda: TODAY)
    row = {"site": None, "lat": 32.8, "lon": -96.8, "date": TODAY, "aqi": 40,
           "pollutant": "Ozone", "county_code": 113, "county_name": "Dallas"}
    database, log = fake_db([], [row])
    out = database.map_points()
    assert out["sites"][0]["site"] == "Dallas County"
    assert log[0][1] == (TODAY - timedelta(days=2),)
    assert 'JOIN "Counties"' in log[1][0]
    assert map_body([{**row, "county_name": None}])["sites"][0]["site"] == "Unknown County"


# ---------- L5: ASCII-only zip ----------
def test_full_width_zip_is_400(client):
    assert client.get("/api/zip/７５２０１").status_code == 400
    assert client.get("/api/zip/75201").status_code == 200


# ---------- H1: health freshness ----------
def test_freshness_reports_missing_days():
    today = date(2026, 12, 9)
    days = [today - timedelta(days=k) for k in range(1, 8)]
    pairs = [(1, d) for d in days] + [(2, d) for d in days if d.day not in (5, 6)]
    out = api.freshness(pairs, [1, 2], today, today)
    assert out == {"data_through": "2026-12-09", "stale": False,
                   "missing_days": {"2026-12-05": 1, "2026-12-06": 1},
                   "counties_missing_days": 1}


def test_freshness_stale_when_no_recent_data():
    today = date(2026, 12, 9)
    out = api.freshness([], [1], date(2026, 12, 7), today)
    assert out["stale"] is True and out["counties_missing_days"] == 1
    assert api.freshness([], [1], None, today)["data_through"] is None


def test_health_reports_freshness(client):
    data = client.get("/api/health").get_json()
    assert data["status"] == "ok" and data["data_through"] == "2025-12-31"
    assert data["stale"] is True  # the fixture's data ends in 2025
    assert data["counties_missing_days"] == 3


def test_health_uses_database_freshness(monkeypatch):
    monkeypatch.setattr(db, "central_today", lambda: TODAY)
    database, log = fake_db([{"county_code": 1, "date": TODAY}])
    pairs, newest = database.recent_county_days(TODAY - timedelta(days=7))
    assert pairs == [(1, TODAY)] and newest == TODAY
    assert log[0][1] == (TODAY - timedelta(days=7),)
