# Backend: Flask REST API

Serves AQI data and forecasts to the frontend. AQI history, current readings,
ZIP lookups, map points, and pollutant history are read from Supabase PostgreSQL.
The existing model artifacts and weather inputs still power the forecast API.

## Setup and run

You need the model data and trained model first. See
[../model/README.md](../model/README.md). Copy `.env.example` to `.env` and set
`DATABASE_URL` and `GOOGLE_AIR_QUALITY_API_KEY`. Keep both values server-side;
do not expose them to the Next.js frontend.

Use the **Session pooler** connection URI copied from Supabase Dashboard >
**Connect**. The direct database hostname can resolve only to IPv6, which will
fail from IPv4-only networks with `Network is unreachable`. Keep `sslmode=require`
in the URI; the backend also enforces SSL and uses a 10-second connection
timeout.

The backend expects the existing `aqi_metrics`, `weather_metrics`, and
case-sensitive `"Counties"` tables shown in your schema. Apply
`migrations/001_air_quality.sql` in the Supabase SQL Editor to add the ZIP,
pollutant, monitor, and Google realtime tables before importing data.

On Linux, the Vercel build hook bundles `libgomp.so.1` from the build environment.
`run.py` preloads that exact-soname library before importing the saved LightGBM
model; local runs use the system library. On macOS, install it first with
`brew install libomp`, or LightGBM fails to import (`Library not loaded: @rpath/libomp.dylib`).

```bash
cd backend
python -m venv .venv
pip install -r requirements.txt
python import_historical.py
python run.py
python -m pytest
```

If AQI history is already in Supabase and only ZIP searches need seeding, run
`python import_historical.py --zip-only`.

`data/zip_county.csv` (Texas ZIP → county) is committed. To rebuild it from
Census files, run `python build_zip_lookup.py`.

### Live data: Google air quality and Open-Meteo weather

Two scheduled scripts keep the database current. Run both once a day, shortly after
midnight Central time, weather first, then restart the API (forecasts are computed when
it starts):

```bash
python sync_weather.py              # today -7 days .. +2 days, all 254 counties
python sync_google_air_quality.py   # Google hours since the last run -> daily AQI
```

**Weather** (`sync_weather.py`): Open-Meteo's forecast API (no key), same variables,
units and Central-time days as the model's training data (`config.WEATHER_VARS`), 50
counties per request. The model leans on tomorrow's weather, so without this run the
forecast has no weather input. Newer forecasts replace older ones in `weather_metrics`.

**Air quality** (`sync_google_air_quality.py`): one `history:lookup` call per county
returns every hour since that county's newest stored hour (up to 30 days), stored in
`google_realtime_readings`. Google's history runs about 3 hours behind, so counties
updated in the last 20 hours are skipped (`--min-gap`), and a run stops after 300
calls (`--max-calls`), so extra runs cost nothing. `--hours 720` backfills 30 days.

The script then recomputes the **daily AQI** for each day that got new hours and writes
it to `aqi_metrics`, which the model, history and map read. The daily value follows
EPA's daily AQI (what the model was trained on): PM2.5/PM10 from the 24-hour average
concentration, ozone/CO from the highest 8-hour average, NO2/SO2 from the highest hour,
and the day's AQI is the highest of those. Days are Central-time calendar days; past days
need 18 of 24 hours, today may be partial. Against AirNow monitors (Nov 5 - Dec 2), this
matched better than averaging Google's hourly index (r 0.64 vs 0.57, MAE 8.3 vs 9.5) but
reads about 6 points high: see `../model/reports/google_validation.md`
(`python validate_google.py` re-runs it).

Monitor data wins: days before Dec 3, 2026 (`LIVE_SINCE` in `app/database.py`) keep
their EPA/AirNow values and Google only fills missing county-days. From Dec 3 on, Google
owns the day and each run may rewrite it.

**Cost.** Google bills each call (each history page) and gives 10,000 free calls a
month, then $5 per 1,000. Once a day is ~254 calls (~7,600/month, free). The earlier
plan of calling `currentConditions` every 15 minutes would be ~24,000 calls a day,
about $2,500 a month. Run more often only if you accept the cost.

**Earlier gaps.** Texas monitors stopped reporting to AirNow on Nov 26, 2026; the gap to
Dec 2 was filled from Google's history. For older gaps, AirNow's daily archive:

```bash
python sync_airnow_history.py --days 245
```

## Endpoints

All endpoints are `GET` and return JSON. Errors look like `{"error": "..."}` with status 400 or 404.

County codes are EPA's 3-digit Texas county codes: Dallas = 113, Harris = 201, Travis = 453, El Paso = 141.

| Endpoint | Returns |
| :-- | :-- |
| `/api/health` | `{status, counties, data_through}` |
| `/api/zip/<zip>` | Zip → county, latest AQI and forecast. If the zip's county has no recent monitor data, it uses the nearest county that does (`uses_nearest_county: true`, `distance_km`). |
| `/api/counties` | Every county with data: `{county_code, county_name, lat, lon, latest_date, latest_aqi, latest_category, has_forecast}` |
| `/api/counties/<code>` | One county (same fields) |
| `/api/counties/<code>/history?start=YYYY-MM-DD&end=YYYY-MM-DD` | `{points: [{date, aqi, category, driver}]}`. Defaults to the last 365 days. `driver` is the pollutant behind that day's AQI. |
| `/api/counties/<code>/forecast` | `{forecast_date, predicted_aqi, category, expected_error}`. Returns 404 if the county stopped reporting. |
| `/api/forecast` | Forecasts for all counties |
| `/api/counties/<code>/pollutants?days=30` | Daily AQI per pollutant from AirNow monitors, with Google estimates on days the monitors don't cover (`estimated_from`), plus the latest value of each |
| `/api/map` | Each county's latest daily AQI at its center (`site, lat, lon, aqi, pollutant`) for the map heatmap; falls back to AirNow monitors if there is no recent data |
| `/api/model` | Model accuracy numbers for the "how accurate is this" display |

Example: `GET /api/zip/75201` returns

```json
{
  "zip": "75201", "home_county_name": "Dallas", "uses_nearest_county": false, "distance_km": 0.0,
  "county": {"county_code": 113, "county_name": "Dallas", "latest_aqi": 41, "latest_category": "Good", "...": "..."},
  "forecast": {"forecast_date": "2026-04-01", "predicted_aqi": 45, "category": "Good", "expected_error": 9.8}
}
```

`expected_error` means the model is usually within about ±N AQI points for that county.

## Layout

- `app/__init__.py`: routes
- `app/database.py`: PostgreSQL queries and writes
- `app/aqi.py`: EPA AQI per pollutant and the daily AQI from Google's hourly readings
- `app/store.py`: database-backed AQI and ZIP reads plus forecast/model logic
- `migrations/001_air_quality.sql`: Supabase schema
- `import_historical.py`: one-time EPA/AirNow/ZIP import
- `sync_google_air_quality.py`: scheduled Google ingestion + daily AQI
- `sync_weather.py`: scheduled Open-Meteo weather (today and the next 2 days)
- `validate_google.py`: Google vs EPA monitor comparison report
- `tests/`: API, sync and model tests on a small fake dataset, no database or network (78% coverage)
- CORS allows `http://localhost:3000` (the Next.js dev server). Change
  `CORS_ORIGINS` in `app/__init__.py` for deployment.

Tests continue to use local fixture data without a database. Non-test API
startup requires `DATABASE_URL`.
