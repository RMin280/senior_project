from datetime import date

import pandas as pd

import sync_weather
from config import WEATHER_VARS


def place(days):
    daily = {"time": days}
    daily.update({v: [1.0] * len(days) for v in WEATHER_VARS})
    return {"daily": daily}


def test_parse_batch_tags_each_location_with_its_county():
    out = sync_weather.parse_batch([1, 3], [place(["2026-12-04", "2026-12-05"]),
                                            place(["2026-12-04", "2026-12-05"])])
    assert list(out.columns) == ["county_code", "date", *WEATHER_VARS]
    assert out["county_code"].tolist() == [1, 1, 3, 3]
    assert out["date"].iloc[1] == date(2026, 12, 5)


def test_parse_batch_accepts_a_single_location():
    out = sync_weather.parse_batch([7], place(["2026-12-04"]))
    assert out["county_code"].tolist() == [7]


def test_fetch_batches_counties_and_asks_for_tomorrow(monkeypatch):
    calls = []

    def fake_get(session, params):
        calls.append(params)
        n = len(params["latitude"].split(","))
        return [place(["2026-12-04", "2026-12-05"]) for _ in range(n)]

    monkeypatch.setattr(sync_weather, "_get", fake_get)
    counties = pd.DataFrame({"county_code": range(1, 121), "lat": 30.0, "lon": -97.0})
    out = sync_weather.fetch(counties, past_days=7, forecast_days=3)
    assert len(calls) == 3  # 50 counties per request
    assert calls[0]["forecast_days"] == 3 and calls[0]["timezone"] == "America/Chicago"
    assert out["county_code"].nunique() == 120
