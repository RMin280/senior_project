from datetime import date, datetime, timedelta, timezone

from app.aqi import daily_aqi, local_day, pollutant_aqi


def test_band_edges_and_interpolation():
    assert pollutant_aqi("pm25", 9.0) == 50
    assert pollutant_aqi("pm25", 35.4) == 100
    assert pollutant_aqi("pm25", 12.0) == 56
    assert pollutant_aqi("pm10", 202.1) == 124
    assert pollutant_aqi("o3", 70) == 100
    assert pollutant_aqi("co", 0.16452) == 1  # ppm, truncated to 0.1


def test_off_the_scale_and_unknown():
    assert pollutant_aqi("pm10", 900) == 500
    assert pollutant_aqi("o3", 400) == 300  # the 8-hour table ends at Very Unhealthy
    assert pollutant_aqi("nh3", 5) is None
    assert pollutant_aqi("pm25", None) is None


UNITS = {"co": "PARTS_PER_BILLION", "o3": "PARTS_PER_BILLION", "no2": "PARTS_PER_BILLION",
         "so2": "PARTS_PER_BILLION", "pm25": "MICROGRAMS_PER_CUBIC_METER",
         "pm10": "MICROGRAMS_PER_CUBIC_METER"}
DEC4 = datetime(2026, 12, 4, 6, tzinfo=timezone.utc)  # midnight Dec 4, Central time


def hour(k, aqi=40, main="pm25", **concentrations):
    return {"observed_at": DEC4 + timedelta(hours=k), "aqi": aqi, "dominant_pollutant": main,
            "pollutants": [{"code": code, "concentration": {"value": v, "units": UNITS[code]}}
                           for code, v in concentrations.items()]}


def test_days_are_central_time():
    assert local_day(DEC4) == date(2026, 12, 4)
    assert local_day(DEC4 - timedelta(hours=1)) == date(2026, 12, 3)


def test_daily_aqi_uses_epa_averaging_windows():
    # PM2.5 alternates 6 and 14 (24-hour mean 10 -> 53); ozone sits at 30 ppb except
    # 8 straight hours at 60 (highest 8-hour mean 60 -> 67), so ozone sets the day
    hours = [hour(k, pm25=6.0 if k % 2 else 14.0, o3=60 if 10 <= k < 18 else 30,
                  co=400.0) for k in range(24)]
    out = daily_aqi(hours)
    assert out == {date(2026, 12, 4): {
        "aqi": 67, "main": "Ozone", "hours": 24,
        "pollutants": {"PM2.5": 53, "Ozone": 67, "CO": 5}}}


def test_compact_concentrations_match_googles_list():
    hours = [hour(k, pm25=6.0 if k % 2 else 14.0, o3=60 if 10 <= k < 18 else 30,
                  co=400.0) for k in range(24)]
    compact = [{"observed_at": h["observed_at"], "aqi": h["aqi"],
                "dominant_pollutant": h["dominant_pollutant"],
                "concentrations": {p["code"]: p["concentration"]["value"] / (
                    1000 if p["code"] == "co" else 1) for p in h["pollutants"]}}
               for h in hours]
    assert daily_aqi(compact) == daily_aqi(hours)


def test_short_days_skip_incomplete_8_hour_windows():
    # One hour: PM2.5 counts, ozone needs 6 of 8 hours for a window
    out = daily_aqi([hour(0, pm25=12.0, o3=80)])
    assert out[date(2026, 12, 4)]["pollutants"] == {"PM2.5": 56}


def test_days_without_concentrations_average_googles_index():
    out = daily_aqi([hour(0, 40, "pm25"), hour(1, 61, "o3"), hour(2, 50, "pm25"),
                     {**hour(3, 30), "dominant_pollutant": None}])
    assert out == {date(2026, 12, 4): {"aqi": 45, "main": "PM2.5", "pollutants": {},
                                       "hours": 4}}
