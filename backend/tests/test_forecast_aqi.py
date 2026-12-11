"""Forecast freshness (M1/A1), EPA AQI details (A2-A4), the predictions filter (M2),
livability per covered year (L4) and in-memory county lookups (P3)."""
import threading
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from app.aqi import _day_hours, daily_aqi, ozone_1h_aqi, pollutant_aqi
from app.livability import county_summaries
from app.store import DataStore



# ---------- A3: EPA rounds half up ----------
def test_rounding_is_half_up():
    assert pollutant_aqi("o3", 72) == 105   # 104.5
    assert pollutant_aqi("o3", 76) == 119   # 118.5
    assert pollutant_aqi("o3", 153) == 251  # 250.5
    assert pollutant_aqi("co", 1.1) == 13   # 12.5 exactly, not 12.4999...
    assert pollutant_aqi("pm25", 35.5) == 101
    assert pollutant_aqi("pm25", 225.5) == 301


# ---------- A4: above the top breakpoint ----------
def test_above_the_scale():
    assert pollutant_aqi("pm25", 325.4) == 500
    assert pollutant_aqi("pm25", 400) == 500   # EPA: "Beyond the AQI", reported as 500
    assert pollutant_aqi("o3", 250) == 300     # lone 8-hour value: capped at the table top
    assert ozone_1h_aqi(124) is None           # the 1-hour table starts at 125 ppb
    assert ozone_1h_aqi(125) == 101
    assert ozone_1h_aqi(405) == 301
    assert ozone_1h_aqi(900) == 500
    assert ozone_1h_aqi(None) is None


def _hours(start, values, **extra):
    """Hourly rows from `start` (UTC), one per value dict."""
    return [{"observed_at": start + timedelta(hours=k), "aqi": 40, "dominant_pollutant": "o3",
             "concentrations": {**v, **extra}} for k, v in enumerate(values)]


def test_high_8_hour_ozone_uses_the_1_hour_table():
    midnight = datetime(2026, 7, 1, 5, tzinfo=timezone.utc)  # Jul 1 00:00 CDT
    o3 = [{"o3": 450 if 8 <= k < 18 else 30} for k in range(24)]
    day = daily_aqi(_hours(midnight, o3))[date(2026, 7, 1)]
    assert day["pollutants"]["Ozone"] == ozone_1h_aqi(450) > 300


# ---------- A2: 8-hour windows labeled by their start hour ----------
def test_ozone_windows_start_7_to_23():
    # The issue's example: 80 ppb from 21:00 Jul 1 to 05:00 Jul 2, 40 otherwise
    midnight = datetime(2026, 7, 1, 5, tzinfo=timezone.utc)
    o3 = [{"o3": 80 if 21 <= k < 30 else 40} for k in range(48)]
    out = daily_aqi(_hours(midnight, o3))
    assert out[date(2026, 7, 1)]["pollutants"]["Ozone"] == pollutant_aqi("o3", 80)  # 133
    assert out[date(2026, 7, 2)]["pollutants"]["Ozone"] == pollutant_aqi("o3", 40)  # 37


def test_co_windows_start_any_hour_but_ozone_does_not():
    midnight = datetime(2026, 12, 4, 6, tzinfo=timezone.utc)  # Dec 4 00:00 CST
    # High for the first 8 hours of the day only: CO's window starting 00:00 counts,
    # ozone's doesn't (its first window starts 07:00)
    hours = _hours(midnight, [{"co": 9.0 if k < 8 else 0.5, "o3": 100 if k < 8 else 20}
                              for k in range(24)])
    day = daily_aqi(hours)[date(2026, 12, 4)]
    assert day["pollutants"]["CO"] == pollutant_aqi("co", 9.0)
    assert day["pollutants"]["Ozone"] < pollutant_aqi("o3", 60)


def test_dst_days_have_23_and_25_hours():
    assert len(_day_hours(date(2026, 3, 8))) == 23
    assert len(_day_hours(date(2026, 11, 1))) == 25
    assert len(_day_hours(date(2026, 12, 4))) == 24


def test_pandas_timestamps_and_naive_utc_work():
    midnight = datetime(2026, 12, 4, 6, tzinfo=timezone.utc)
    rows = _hours(midnight, [{"pm25": 12.0}] * 3)
    as_ts = [{**r, "observed_at": pd.Timestamp(r["observed_at"])} for r in rows]
    naive = [{**r, "observed_at": r["observed_at"].replace(tzinfo=None)} for r in rows]
    assert daily_aqi(as_ts) == daily_aqi(naive) == daily_aqi(rows)


# ---------- suspected aqi.py:128: null Google index ----------
def test_fallback_ignores_hours_without_an_index():
    midnight = datetime(2026, 12, 4, 6, tzinfo=timezone.utc)
    rows = [{"observed_at": midnight + timedelta(hours=k), "aqi": a,
             "dominant_pollutant": "pm25", "pollutants": []}
            for k, a in enumerate([40, None, 51])]
    assert daily_aqi(rows)[date(2026, 12, 4)]["aqi"] == 46  # 45.5 rounds up
    for r in rows:
        r["aqi"] = None
    assert daily_aqi(rows) == {}


# ---------- A1 (sync side): incomplete past days are removed ----------
def test_sync_deletes_incomplete_past_days():
    import sync_google_air_quality as sync

    start = datetime(2026, 12, 4, 6, tzinfo=timezone.utc)  # Dec 4 00:00 CST
    ks = list(range(24)) + list(range(24, 34)) + list(range(48, 72))  # Dec 5: 10 hours
    hours = {201: [{"observed_at": start + timedelta(hours=k), "aqi": 40,
                    "dominant_pollutant": "PM2.5", "pollutants": []} for k in ks]}

    class Cursor:
        def __init__(self, log):
            self.log = log

        def executemany(self, sql, params):
            self.log.append((sql, list(params)))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class FakeDb:
        def __init__(self):
            self.sql, self.saved, self.asked = [], None, None

        def hours_from(self, day):
            self.asked = day
            return hours

        def save_daily(self, rows):
            self.saved = rows

        def connect(self):
            db = self

            class Conn:
                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def cursor(self):
                    return Cursor(db.sql)
            return Conn()

    db = FakeDb()
    sync.update_daily(db, date(2026, 12, 4))
    assert db.asked == date(2026, 12, 3)  # a day early, for its last 8-hour windows
    assert [r[1] for r in db.saved] == [date(2026, 12, 4), date(2026, 12, 6)]
    assert len(db.sql) == 1 and "DELETE FROM aqi_metrics" in db.sql[0][0]
    assert db.sql[0][1] == [(201, date(2026, 12, 5))]

    assert sync.incomplete_days(hours, date(2026, 12, 4), today=date(2026, 12, 5)) == []
    # Days before LIVE_SINCE may be monitor values: never deleted
    assert sync.delete_daily(db, [(201, date(2026, 11, 1))]) == 0
    assert sync.MIN_DAY_HOURS == 18


# ---------- M2: the predictions filter ----------
@pytest.fixture()
def store(app):
    return app.extensions["store"]


def test_predictions_reject_bad_dates(store):
    for bad in ("abc", "nat", "2025-01-01T00:00Z"):
        with pytest.raises(ValueError):
            store.model_predictions(113, start=bad)
    with pytest.raises(ValueError):
        store.model_predictions(113, start="2025-12-09", end="2025-12-01")
    assert len(store.model_predictions(113, start="")["dates"]) == 10  # blank = no filter


def test_predictions_accept_dates_and_nan_actuals(store, monkeypatch):
    preds = store.comparison_preds.copy()
    preds.loc[preds.index[-1], "actual"] = np.nan
    preds.loc[preds.index[0], "LightGBM"] = np.nan
    preds["actual"] = preds["actual"].where(preds["actual"].isna(), 40.5)
    monkeypatch.setattr(store, "comparison_preds", preds)
    p = store.model_predictions(113, start=date(2025, 12, 1), end=date(2025, 12, 10))
    assert len(p["dates"]) == 10
    assert p["actual"][0] == 41 and p["actual"][-1] is None  # half up; NaN -> null
    assert p["predictions"]["LightGBM"][0] is None


# ---------- L4 ----------
def test_unhealthy_days_per_year_uses_covered_years():
    dates = pd.date_range("2020-01-01", "2024-12-31")
    full = pd.DataFrame({"county_code": 1, "date": dates, "aqi": 120,
                         "defining_parameter": "Ozone"})
    sparse = full[full["date"].dt.day % 2 == 0].assign(county_code=2)  # ~half the days
    s = county_summaries(pd.concat([full, sparse]))
    assert s[1]["unhealthy_days_per_year"] == 365.4
    assert s[2]["unhealthy_days_per_year"] == 365.4  # not ~180
    assert s[2]["reliable"] is False


# ---------- predict.latest_forecasts ----------
@pytest.fixture(scope="module")
def bundle(app):
    from predict import load_model
    return load_model(app.config["MODEL_PATH"])


def test_latest_forecasts_skip_stale_counties_and_aim_at_tomorrow(raw, bundle):
    from predict import latest_forecasts

    aqi, weather = raw
    out = latest_forecasts(bundle, aqi, weather, date(2025, 12, 31))
    assert set(out["county_code"]) == {113, 201}  # Fayette stopped in June
    assert (out["forecast_date"] == date(2026, 1, 1)).all()
    assert set(out["county_name"]) == {"Dallas", "Harris"}

    # Data through yesterday: chained through today, still a forecast for tomorrow
    out = latest_forecasts(bundle, aqi, weather, date(2026, 1, 1))
    assert (out["forecast_date"] == date(2026, 1, 2)).all() and len(out) == 2

    # Today's row is partial: not an input
    late = pd.concat([aqi, aqi[aqi["county_code"] == 113].tail(1).assign(
        date=pd.Timestamp("2026-01-01"), aqi=400)])
    a = latest_forecasts(bundle, late, weather, date(2026, 1, 1),
                         complete_through=date(2025, 12, 31))
    pd.testing.assert_frame_equal(a, out)

    assert latest_forecasts(bundle, aqi, weather, date(2026, 1, 5)).empty


# ---------- M1/A1/P3: a long-running store with a database ----------
class FakeDatabase:
    def __init__(self, aqi, weather):
        self.aqi, self.weather = aqi, weather
        self.loads, self.version, self.fail, self.slow = 0, 1, False, 0

    def load_daily(self):
        self.loads += 1
        if self.fail:
            raise RuntimeError("database down")
        time.sleep(self.slow)
        return self.aqi.copy()

    def load_weather(self):
        return self.weather

    def load_counties(self):
        return pd.DataFrame({"county_code": [113, 201, 149],
                             "county_name": ["Dallas", "Harris", "Fayette"],
                             "lat": [Decimal("32.79"), Decimal("29.76"), Decimal("29.91")],
                             "lon": [Decimal("-96.82"), Decimal("-95.37"), Decimal("-96.90")]})

    def data_version(self):
        return self.version

    def zip(self, zip_code):
        return {"77002": {"zip": "77002", "county_code": 201, "county_name": "Harris",
                          "lat": Decimal("29.75"), "lon": Decimal("-95.36")}}.get(zip_code)

    def county(self, code):
        raise AssertionError("county data is in memory (P3)")

    list_counties = county


@pytest.fixture()
def live(app, raw):
    aqi, weather = raw
    aqi = aqi.drop(columns=["county_name", "n_sites"])
    # Today's (Jan 1) partial row for Dallas
    aqi = pd.concat([aqi, pd.DataFrame([{"county_code": 113, "date": pd.Timestamp("2026-01-01"),
                                         "aqi": 400, "defining_parameter": "PM2.5"}])])
    db = FakeDatabase(aqi, weather)
    clock = {"today": date(2026, 1, 1)}
    c = app.config
    store = DataStore(c["DATA_DIR"], c["MODEL_PATH"], c["METRICS_PATH"], c["ZIP_PATH"],
                      database=db, clock=lambda: clock["today"])
    assert db.loads == 0  # nothing loaded at startup: a cold start stays fast
    store.all_forecasts()  # the first request that needs forecasts loads them
    assert db.loads == 1
    return store, db, clock


def _never_stale(store, today):
    for f in store.all_forecasts():
        assert f["forecast_date"] == str(today + timedelta(days=1))


def test_forecasts_follow_the_central_day(live):
    store, db, clock = live
    # Jan 1: newest complete day is Dec 31 for both; Dallas's partial Jan 1 is ignored
    assert {f["county_code"] for f in store.all_forecasts()} == {113, 201}
    _never_stale(store, clock["today"])
    assert db.loads == 1

    clock["today"] = date(2026, 1, 2)  # a new day: reloaded once, lazily
    fc = store.forecast(113)
    assert db.loads == 2
    assert fc["forecast_date"] == "2026-01-03"
    assert store.forecast(201) is None  # newest day Dec 31 is two days old
    _never_stale(store, clock["today"])

    # has_forecast agrees with /forecast, and both come from memory (P3)
    has = {c["county_code"]: c["has_forecast"] for c in store.list_counties()}
    assert has == {113: True, 149: False, 201: False}
    assert store.county(201)["has_forecast"] is False
    assert store.county(999) is None

    # Harris ZIP falls back to the nearest county WITH a forecast; Decimals are fine
    z = store.lookup_zip("77002")
    assert z["uses_nearest_county"] and z["county"]["county_code"] == 113
    assert z["forecast"]["forecast_date"] == "2026-01-03"
    assert store.lookup_zip("00000") is None


def test_a_failed_reload_never_serves_stale_forecasts(live):
    store, db, clock = live
    db.fail = True
    clock["today"] = date(2026, 1, 3)
    assert store.all_forecasts() == []  # data only through Jan 1 (loaded Jan 1, partial)
    assert store.data_end == pd.Timestamp("2026-01-01")


def test_new_data_is_picked_up_via_the_version_hook(live):
    store, db, clock = live
    store.all_forecasts()
    assert db.loads == 1
    store._next_check = 0
    store.all_forecasts()  # same version: no reload
    assert db.loads == 1
    db.version, store._next_check = 2, 0
    store.all_forecasts()
    assert db.loads == 2
    store.refresh()
    assert db.loads == 3


def test_concurrent_requests_recompute_once(live):
    store, db, clock = live
    db.slow = 0.05
    clock["today"] = date(2026, 1, 2)
    results = []
    threads = [threading.Thread(target=lambda: results.append(store.forecast(113)))
               for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert db.loads == 2
    assert all(r["forecast_date"] == "2026-01-03" for r in results)
