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
