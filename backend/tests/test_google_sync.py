import pandas as pd
import pytest

from sync_google_air_quality import parse_response


def test_google_reading_prefers_us_epa_index():
    reading = parse_response(113, {
        "dateTime": "2026-12-03T20:00:00Z",
        "indexes": [
            {"code": "uaqi", "aqi": 42, "category": "Good"},
            {"code": "usa_epa", "aqi": 51, "category": "Moderate air quality",
             "dominantPollutant": "pm25"},
        ],
        "pollutants": [{"code": "pm25"}],
    })

    assert reading["county_code"] == 113
    assert reading["aqi"] == 51
    assert reading["category"] == "Moderate"
    assert reading["dominant_pollutant"] == "PM2.5"
    assert reading["observed_at"].isoformat() == "2026-12-03T20:00:00+00:00"


def test_google_reading_rejects_missing_aqi_index():
    with pytest.raises(ValueError, match="no supported AQI index"):
        parse_response(113, {"dateTime": "2026-12-03T20:00:00Z", "indexes": []})


from datetime import date, datetime, timedelta, timezone  # noqa: E402

import sync_google_air_quality as sync_module  # noqa: E402
from sync_google_air_quality import daily_rows, fetch_hours, hours_to_fetch  # noqa: E402

NOW = datetime(2026, 12, 4, 21, tzinfo=timezone.utc)


def test_hours_to_fetch_catches_up_since_the_last_hour():
    assert hours_to_fetch(None, NOW) == 720  # new county: the full 30 days
    assert hours_to_fetch(NOW - timedelta(hours=2), NOW) == 0
    assert hours_to_fetch(NOW - timedelta(hours=19), NOW) == 0  # under a day: skip
    assert hours_to_fetch(NOW - timedelta(hours=6), NOW, min_gap=4) == 6
    assert hours_to_fetch(NOW - timedelta(hours=25, minutes=30), NOW) == 26
    assert hours_to_fetch(NOW - timedelta(days=90), NOW) == 720
    assert hours_to_fetch(NOW, NOW, forced=1000) == 720


class FakeResponse:
    def __init__(self, status, payload=None):
        self.status_code, self.payload = status, payload or {}

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeSession:
    def __init__(self, responses):
        self.responses, self.bodies = list(responses), []

    def post(self, url, params, json, timeout):
        self.bodies.append(dict(json))
        return self.responses.pop(0)


def test_fetch_hours_follows_pages_and_retries(monkeypatch):
    monkeypatch.setattr(sync_module.time, "sleep", lambda _: None)
    session = FakeSession([
        FakeResponse(503),
        FakeResponse(200, {"hoursInfo": [{"dateTime": "a"}], "nextPageToken": "next"}),
        FakeResponse(200, {"hoursInfo": [{"dateTime": "b"}]}),
    ])
    found, calls = fetch_hours(session, "key", 29.7, -95.3, 200)
    assert [h["dateTime"] for h in found] == ["a", "b"]
    assert calls == 2
    assert session.bodies[0]["hours"] == 200 and session.bodies[-1]["pageToken"] == "next"


def test_fetch_hours_gives_up_after_repeated_errors(monkeypatch):
    monkeypatch.setattr(sync_module.time, "sleep", lambda _: None)
    with pytest.raises(RuntimeError):
        fetch_hours(FakeSession([FakeResponse(503)] * 5), "key", 29.7, -95.3, 24)


def test_daily_rows_skip_incomplete_past_days():
    start = datetime(2026, 12, 2, 6, tzinfo=timezone.utc)  # midnight Dec 2, Central
    hours = [{"observed_at": start + timedelta(hours=k), "aqi": 40,
              "dominant_pollutant": "PM2.5", "pollutants": []}
             for k in list(range(10)) + list(range(24, 48)) + [48, 49]]
    rows = daily_rows({201: hours}, date(2026, 12, 2), today=date(2026, 12, 4))
    # Dec 2 has 10 hours (dropped), Dec 3 is complete, Dec 4 is today (partial is fine)
    assert rows == [(201, date(2026, 12, 3), 40, "PM2.5"), (201, date(2026, 12, 4), 40, "PM2.5")]


def test_sync_stops_at_the_call_limit(monkeypatch, capsys):
    import app.database

    class FakeDatabase:
        def __init__(self, url):
            self.saved = []

        def load_counties(self):
            return pd.DataFrame({"county_code": [1, 3, 5], "lat": 30.0, "lon": -97.0})

        def latest_reading_times(self):
            return {}  # new counties: 720 hours = 5 pages each

        def save_hours(self, readings):
            self.saved += readings

        def hours_from(self, day):
            return {}

        def save_daily(self, rows):
            pass

    fetched = []
    monkeypatch.setattr(app.database, "AirQualityDatabase", FakeDatabase)
    monkeypatch.setattr(sync_module, "fetch_hours",
                        lambda s, k, lat, lon, hours: (fetched.append(hours) or [], 5))
    monkeypatch.setenv("GOOGLE_AIR_QUALITY_API_KEY", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql://unused")
    sync_module.sync(max_calls=12)
    assert len(fetched) == 2  # a third county would make 15 calls
    assert "1 counties left" in capsys.readouterr().out
