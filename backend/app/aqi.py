"""Per-pollutant and daily AQI from Google's hourly concentrations.

EPA's AQI formula per pollutant (40 CFR 58 Appendix G; PM2.5 as revised in 2024): find
the concentration's band and interpolate the index linearly within it.
"""
import math
from collections import Counter, defaultdict
from datetime import timedelta
from statistics import mean
from zoneinfo import ZoneInfo

# Google's pollutant codes, as the EPA data (and the pages) name them
POLLUTANT_NAMES = {"pm25": "PM2.5", "pm10": "PM10", "o3": "Ozone", "no2": "NO2",
                   "co": "CO", "so2": "SO2"}


def pollutant_name(code):
    return POLLUTANT_NAMES.get(code, code)


# Index bands: Good, Moderate, Unhealthy for Sensitive Groups, Unhealthy, Very
# Unhealthy, Hazardous
AQI_BANDS = [(0, 50), (51, 100), (101, 150), (151, 200), (201, 300), (301, 500)]
# Per pollutant: decimals EPA truncates to, and each band's concentration range
BREAKPOINTS = {
    # µg/m³, 24-hour
    "pm25": (1, [(0.0, 9.0), (9.1, 35.4), (35.5, 55.4), (55.5, 125.4), (125.5, 225.4),
                 (225.5, 325.4)]),
    "pm10": (0, [(0, 54), (55, 154), (155, 254), (255, 354), (355, 424), (425, 604)]),
    # ppb, 8-hour; EPA's 8-hour table stops at Very Unhealthy
    "o3": (0, [(0, 54), (55, 70), (71, 85), (86, 105), (106, 200)]),
    # ppb, 1-hour
    "no2": (0, [(0, 53), (54, 100), (101, 360), (361, 649), (650, 1249), (1250, 2049)]),
    # ppm, 8-hour
    "co": (1, [(0.0, 4.4), (4.5, 9.4), (9.5, 12.4), (12.5, 15.4), (15.5, 30.4),
               (30.5, 50.4)]),
    # ppb, 1-hour
    "so2": (0, [(0, 35), (36, 75), (76, 185), (186, 304), (305, 604), (605, 1004)]),
}


def pollutant_aqi(code, concentration):
    """EPA AQI for one pollutant's concentration, in the units above; None if unknown."""
    if code not in BREAKPOINTS or concentration is None:
        return None
    decimals, table = BREAKPOINTS[code]
    scale = 10 ** decimals
    c = math.floor(max(concentration, 0) * scale) / scale
    for (c_lo, c_hi), (i_lo, i_hi) in zip(table, AQI_BANDS):
        if c <= c_hi:
            return round((i_hi - i_lo) / (c_hi - c_lo) * (c - c_lo) + i_lo)
    return AQI_BANDS[len(table) - 1][1]


# How EPA turns each pollutant's hourly readings into a daily value: the window it
# averages over (hours) and whether the day takes that window's mean or its highest value.
DAILY_RULES = {"pm25": (24, "mean"), "pm10": (24, "mean"), "o3": (8, "max"),
               "co": (8, "max"), "no2": (1, "max"), "so2": (1, "max")}
CENTRAL = ZoneInfo("America/Chicago")


def local_day(moment):
    """The Texas (Central) calendar day an hour belongs to. El Paso's hour off is ignored."""
    return moment.astimezone(CENTRAL).date()


def _concentrations(hour):
    if "concentrations" in hour:
        return {c: v for c, v in (hour["concentrations"] or {}).items() if c in DAILY_RULES}
    found = {}
    for p in hour.get("pollutants") or []:
        amount = p.get("concentration") or {}
        value = amount.get("value")
        if value is None or p.get("code") not in DAILY_RULES:
            continue
        if p["code"] == "co" and amount.get("units") == "PARTS_PER_BILLION":
            value /= 1000  # EPA's CO bands are in ppm
        found[p["code"]] = value
    return found


def daily_aqi(hours):
    """{date: {"aqi", "main", "pollutants": {name: AQI}, "hours"}} from one county's hourly Google
    readings (rows with observed_at, aqi, dominant_pollutant, and either Google's
    pollutants list or concentrations: {code: value in EPA units}).

    Computed the way EPA computes the daily AQI the model was trained on: PM2.5 and PM10
    from the day's 24-hour average concentration, ozone and CO from the highest 8-hour
    average, NO2 and SO2 from the highest hour; the day's AQI is the highest of those and
    "main" is the pollutant behind it. Days are Central-time calendar days; 8-hour windows
    may start the evening before, so pass those hours too (days with fewer than 6 hours
    in a window just skip that window). A day with no concentrations falls back to the
    average of Google's hourly index.
    """
    by_time = {h["observed_at"]: h for h in hours}
    conc = {t: _concentrations(h) for t, h in by_time.items()}
    by_day = defaultdict(list)
    for t in sorted(by_time):
        by_day[local_day(t)].append(t)

    days = {}
    for day, times in by_day.items():
        values = {}
        for code, (window, how) in DAILY_RULES.items():
            if window == 24:
                found = [conc[t][code] for t in times if code in conc[t]]
                daily = mean(found) if found else None
            else:
                averages = []
                for t in times:
                    span = [conc.get(t - timedelta(hours=k), {}).get(code)
                            for k in range(window)]
                    span = [v for v in span if v is not None]
                    if span and len(span) >= math.ceil(window * 0.75):
                        averages.append(mean(span))
                daily = max(averages) if averages else None
            aqi = pollutant_aqi(code, daily)
            if aqi is not None:
                values[pollutant_name(code)] = aqi
        if values:
            main = max(values, key=values.get)
            days[day] = {"aqi": values[main], "main": main, "pollutants": values,
                         "hours": len(times)}
        else:
            readings = [by_time[t] for t in times]
            mains = [r["dominant_pollutant"] for r in readings if r.get("dominant_pollutant")]
            days[day] = {
                "aqi": round(mean(r["aqi"] for r in readings)),
                "main": pollutant_name(Counter(mains).most_common(1)[0][0]) if mains else None,
                "pollutants": {},
                "hours": len(times),
            }
    return days
