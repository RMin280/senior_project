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

### Realtime Google readings

The sync reads county centroids from `model/data/counties.csv`, calls Google's
`currentConditions:lookup` endpoint, and stores the US EPA AQI index when
available. It inserts a county reading only if its Google observation timestamp
is newer than every timestamp already stored for that county. The table's
`(county_code, observed_at)` primary key also prevents duplicate inserts.
For each newly accepted observation from today, it also upserts that county's
daily row in `aqi_metrics`, so the history endpoint and calendar reflect Google
data. It does not backfill `aqi_metrics` with older Google observations.

Google's history endpoint is limited to 30 days. To fill earlier gaps in the
calendar, use the existing AirNow daily archive:

```bash
python sync_airnow_history.py --days 245
```

This adds recent AirNow county, pollutant, and monitor observations without
overwriting existing AQI dates. Adjust `--days` to choose another range.

Run once to test:

```bash
python sync_google_air_quality.py
```

Schedule that command every 15 minutes (for example with cron or your hosting
provider's scheduler). The command exits with an error if Google or PostgreSQL
fails; prior successful county inserts remain committed. It does not backfill
Google history.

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
| `/api/counties/<code>/pollutants?days=30` | Daily AQI per pollutant (`Ozone`, `PM2.5`, `PM10`) from AirNow, plus the latest value of each |
| `/api/map` | Every monitor's latest AQI (`site, lat, lon, aqi, pollutant`) for the map heatmap |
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
- `app/database.py`: PostgreSQL queries and timestamp-safe realtime inserts
- `app/store.py`: database-backed AQI and ZIP reads plus forecast/model logic
- `migrations/001_air_quality.sql`: Supabase schema
- `import_historical.py`: one-time EPA/AirNow/ZIP import
- `sync_google_air_quality.py`: scheduled realtime Google ingestion
- `tests/`: API and model tests on a small fake dataset (95% coverage)
- CORS allows `http://localhost:3000` (the Next.js dev server). Change
  `CORS_ORIGINS` in `app/__init__.py` for deployment.

Tests continue to use local fixture data without a database. Non-test API
startup requires `DATABASE_URL`.
