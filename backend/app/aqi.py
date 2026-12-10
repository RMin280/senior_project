"""Per-pollutant and daily AQI from Google's hourly concentrations.

EPA's AQI formula per pollutant (40 CFR 58 Appendix G; PM2.5 as revised in 2024): find
the concentration's band and interpolate the index linearly within it.
"""
import math
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta, timezone
from fractions import Fraction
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


# 1-hour ozone (ppb). EPA's 8-hour ozone table has no Hazardous band: above 200 ppb
# (8-hour) the AQI comes from the 1-hour table instead (2024 Technical Assistance
# Document for the Reporting of Daily Air Quality, Table 6 note). Undefined below 125 ppb.
O3_1H_BREAKPOINTS = [(125, 164), (165, 204), (205, 404), (405, 604)]
O3_1H_BANDS = AQI_BANDS[2:]
O3_8H_TOP = BREAKPOINTS["o3"][1][-1][1]  # 200 ppb


def _round_half_up(x):
    """EPA rounds the index half up (72 ppb ozone -> 104.5 -> 105), not half to even."""
    return math.floor(x + Fraction(1, 2))


def _truncate(concentration, decimals):
    """EPA truncates (not rounds) to the table's decimals; exact, so bands meet cleanly.
    The tiny epsilon keeps float noise (e.g. 0.57 * 100 = 56.99999...) from dropping a step."""
    scale = 10 ** decimals
    return Fraction(math.floor(max(concentration, 0) * scale + 1e-9), scale)


def _interpolate(c, table, bands):
    """EPA's Equation 1 in exact arithmetic; None above the table's top breakpoint."""
    for (c_lo, c_hi), (i_lo, i_hi) in zip(table, bands):
        lo, hi = Fraction(str(c_lo)), Fraction(str(c_hi))
        if c <= hi:
            return _round_half_up(Fraction(i_hi - i_lo) / (hi - lo) * (c - lo) + i_lo)
    return None


def pollutant_aqi(code, concentration):
    """EPA AQI for one pollutant's concentration, in the units above; None if unknown.

    Above a table's top breakpoint: PM2.5, PM10, CO, NO2 and SO2 report 500, the top of
    the scale (EPA calls these "Beyond the AQI" and reports them as 500). 8-hour ozone
    stops at 200 ppb = 300; daily_aqi() then switches to the 1-hour ozone table when it
    has the hourly values (ozone_1h_aqi), and a lone 8-hour value is capped at 300.
    """
    if code not in BREAKPOINTS or concentration is None:
        return None
    decimals, table = BREAKPOINTS[code]
    aqi = _interpolate(_truncate(concentration, decimals), table, AQI_BANDS)
    return aqi if aqi is not None else AQI_BANDS[len(table) - 1][1]


def ozone_1h_aqi(ppb):
    """AQI from a 1-hour ozone value (ppb); None below 125 ppb, where it isn't defined."""
    if ppb is None:
        return None
    c = _truncate(ppb, 0)
    if c < O3_1H_BREAKPOINTS[0][0]:
        return None
    aqi = _interpolate(c, O3_1H_BREAKPOINTS, O3_1H_BANDS)
    return aqi if aqi is not None else O3_1H_BANDS[-1][1]


# How EPA turns each pollutant's hourly readings into a daily value: the window it
# averages over (hours) and whether the day takes that window's mean or its highest value.
DAILY_RULES = {"pm25": (24, "mean"), "pm10": (24, "mean"), "o3": (8, "max"),
               "co": (8, "max"), "no2": (1, "max"), "so2": (1, "max")}
# EPA labels each 8-hour average by its START hour, and a day's 8-hour maximum is taken
# over the windows that start in that day: 07:00-23:00 for ozone (the last ends 06:59
# the next morning), all 24 hours for CO. Codes not listed use every hour of the day.
WINDOW_START_HOURS = {"o3": range(7, 24)}
CENTRAL = ZoneInfo("America/Chicago")


def local_day(moment):
    """The Texas (Central) calendar day an hour belongs to. El Paso's hour off is ignored."""
    return moment.astimezone(CENTRAL).date()


def _utc(moment):
    if hasattr(moment, "to_pydatetime"):
        moment = moment.to_pydatetime()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _day_hours(day):
    """Every hour that starts in Central day `day`, in UTC (23 or 25 on DST days)."""
    t = datetime.combine(day, time.min, CENTRAL).astimezone(timezone.utc)
    hours = []
    while local_day(t) == day:
        hours.append(t)
        t += timedelta(hours=1)
    return hours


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
    "main" is the pollutant behind it. Days are Central-time calendar days. 8-hour windows
    are labeled by their start hour (see WINDOW_START_HOURS), so a day's last windows run
    into the next morning: pass those hours too. A window needs 6 of its 8 hours, so a
    day still in progress just has fewer windows. A day with no concentrations falls back
    to the average of Google's hourly index (hours without one are ignored).
    """
    by_time = {_utc(h["observed_at"]): h for h in hours}
    conc = {t: _concentrations(h) for t, h in by_time.items()}
    by_day = defaultdict(list)
    for t in sorted(by_time):
        by_day[local_day(t)].append(t)

    days = {}
    for day, times in by_day.items():
        starts = _day_hours(day)
        values = {}
        for code, (window, how) in DAILY_RULES.items():
            if window == 24:
                found = [conc[t][code] for t in times if code in conc[t]]
                daily = mean(found) if found else None
            else:
                allowed = WINDOW_START_HOURS.get(code)
                averages = []
                for start in starts:
                    if allowed is not None and start.astimezone(CENTRAL).hour not in allowed:
                        continue
                    span = [conc.get(start + timedelta(hours=k), {}).get(code)
                            for k in range(window)]
                    span = [v for v in span if v is not None]
                    if span and len(span) >= math.ceil(window * 0.75):
                        averages.append(mean(span))
                daily = max(averages) if averages else None
            aqi = pollutant_aqi(code, daily)
            if code == "o3" and daily is not None and _truncate(daily, 0) > O3_8H_TOP:
                # Beyond the 8-hour table: EPA uses the 1-hour ozone table (A4)
                hourly = [conc[t]["o3"] for t in times if "o3" in conc[t]]
                one_hour = ozone_1h_aqi(max(hourly)) if hourly else None
                aqi = max(aqi, one_hour or 0)
            if aqi is not None:
                values[pollutant_name(code)] = aqi
        if values:
            main = max(values, key=values.get)
            days[day] = {"aqi": values[main], "main": main, "pollutants": values,
                         "hours": len(times)}
            continue
        readings = [by_time[t] for t in times if by_time[t].get("aqi") is not None]
        if not readings:
            continue  # no concentrations and no index: nothing to report for the day
        mains = [r["dominant_pollutant"] for r in readings if r.get("dominant_pollutant")]
        days[day] = {
            "aqi": _round_half_up(Fraction(mean(r["aqi"] for r in readings))),
            "main": pollutant_name(Counter(mains).most_common(1)[0][0]) if mains else None,
            "pollutants": {},
            "hours": len(times),
        }
    return days
