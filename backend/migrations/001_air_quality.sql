-- aqi_metrics, weather_metrics, and "Counties" are the existing application tables.
-- These tables add ZIP lookup, historical pollutant/map data, and Google realtime data.

CREATE TABLE IF NOT EXISTS zip_counties (
    zip TEXT PRIMARY KEY CHECK (zip ~ '^[0-9]{5}$'),
    county_code BIGINT NOT NULL REFERENCES "Counties"(county_code),
    county_name TEXT NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    lon DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS pollutant_daily (
    county_code BIGINT NOT NULL REFERENCES "Counties"(county_code),
    date DATE NOT NULL,
    pollutant TEXT NOT NULL,
    aqi INTEGER NOT NULL,
    PRIMARY KEY (county_code, date, pollutant)
);

CREATE TABLE IF NOT EXISTS monitor_readings (
    full_aqsid TEXT NOT NULL,
    date DATE NOT NULL,
    pollutant TEXT NOT NULL,
    site TEXT NOT NULL,
    aqi INTEGER NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    county_code BIGINT NOT NULL REFERENCES "Counties"(county_code),
    PRIMARY KEY (full_aqsid, date, pollutant)
);

CREATE TABLE IF NOT EXISTS google_realtime_readings (
    county_code BIGINT NOT NULL REFERENCES "Counties"(county_code),
    observed_at TIMESTAMPTZ NOT NULL,
    aqi INTEGER NOT NULL,
    category TEXT,
    dominant_pollutant TEXT,
    indexes JSONB NOT NULL DEFAULT '[]'::jsonb,
    pollutants JSONB NOT NULL DEFAULT '[]'::jsonb,
    PRIMARY KEY (county_code, observed_at)
);

CREATE INDEX IF NOT EXISTS google_realtime_observed_idx
    ON google_realtime_readings (observed_at DESC);
