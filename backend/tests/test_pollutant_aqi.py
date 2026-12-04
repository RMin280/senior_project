from datetime import date

from app.aqi import daily_pollutant_aqi, pollutant_aqi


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


def hour(day, aqi, main, **concentrations):
    units = {"co": "PARTS_PER_BILLION", "o3": "PARTS_PER_BILLION",
             "no2": "PARTS_PER_BILLION", "so2": "PARTS_PER_BILLION",
             "pm25": "MICROGRAMS_PER_CUBIC_METER", "pm10": "MICROGRAMS_PER_CUBIC_METER"}
    return {"date": day, "aqi": aqi, "dominant_pollutant": main,
            "pollutants": [{"code": code, "concentration": {"value": value, "units": units[code]}}
                           for code, value in concentrations.items()]}


def test_main_pollutant_takes_the_overall_aqi_and_others_stay_below_it():
    day = date(2026, 12, 4)
    # PM10's hourly concentration scores 124, but Google's overall index is 61
    out = daily_pollutant_aqi([hour(day, 61, "PM10", pm10=202.1, pm25=7.72, co=164.52)])
    assert out == {day: {"main": "PM10", "aqi": {"PM10": 61, "PM2.5": 43, "CO": 1}}}


def test_a_day_averages_its_hours():
    day = date(2026, 12, 4)
    out = daily_pollutant_aqi([
        hour(day, 40, "pm25", pm25=6.0, o3=30),
        hour(day, 60, "pm25", pm25=14.0, o3=50),
    ])
    # Ozone averages 40 ppb; the main pollutant takes the day's overall AQI, 50
    assert out == {day: {"main": "PM2.5", "aqi": {"PM2.5": 50, "Ozone": 37}}}


def test_hours_without_pollutant_details_add_nothing():
    assert daily_pollutant_aqi([{"date": date(2026, 12, 3), "aqi": 173,
                                 "dominant_pollutant": "pm10", "pollutants": []}]) == {}
