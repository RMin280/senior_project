"""Per-pollutant AQI from Google's hourly concentrations.

EPA's AQI formula per pollutant (40 CFR 58 Appendix G; PM2.5 as revised in 2024): find
the concentration's band and interpolate the index linearly within it.
"""
import math
from collections import Counter, defaultdict
from statistics import mean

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


def daily_pollutant_aqi(hours):
    """{date: {"main": name, "aqi": {pollutant name: AQI}}} from one county's hourly
    Google readings (rows with date, aqi, dominant_pollutant, pollutants). "main" is the
    pollutant Google names as setting the day's AQI (most often across its hours).

    Each pollutant's AQI comes from its average concentration that day. Google's own
    index averages over longer periods than one hour, so a single hour's spike can score
    far above it; since the overall AQI is the highest pollutant's, the day's main
    pollutant takes the day's overall AQI and no other pollutant goes above it. That keeps
    the pollutants in line with the reading the page leads with.
    """
    by_day = defaultdict(list)
    for hour in hours:
        by_day[hour["date"]].append(hour)

    days = {}
    for day, readings in by_day.items():
        overall = round(mean(r["aqi"] for r in readings))
        mains = [pollutant_name(r["dominant_pollutant"]) for r in readings
                 if r["dominant_pollutant"]]
        main = Counter(mains).most_common(1)[0][0] if mains else None
        concentrations = defaultdict(list)
        for r in readings:
            for p in r["pollutants"] or []:
                amount = p.get("concentration") or {}
                value = amount.get("value")
                if value is None:
                    continue
                if p.get("code") == "co" and amount.get("units") == "PARTS_PER_BILLION":
                    value /= 1000  # EPA's CO bands are in ppm
                concentrations[p.get("code")].append(value)
        values = {}
        for code, found in concentrations.items():
            aqi = pollutant_aqi(code, mean(found))
            if aqi is None:
                continue
            name = pollutant_name(code)
            values[name] = overall if name == main else min(aqi, overall)
        if values:
            days[day] = {"main": main, "aqi": values}
    return days
