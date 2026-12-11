import "server-only"
import { cacheLife } from "next/cache"
import { compactHistory } from "./history"

// Data calls are cached for a minute (the map's for an hour), so going back
// and forth between the map and dashboard doesn't wait on the API again.
// 127.0.0.1, not localhost: on Windows "localhost" tries IPv6 first and every call
// waits ~200ms before falling back to the API on IPv4
const API_URL = process.env.API_URL ?? "http://127.0.0.1:5000"

// A hung API fails the request (and shows the error page) instead of leaving the
// page on its loading skeleton forever
const TIMEOUT_MS = 10_000

function apiFetch(path: string, timeoutMs = TIMEOUT_MS) {
  return fetch(`${API_URL}${path}`, { signal: AbortSignal.timeout(timeoutMs) })
}

export type County = {
  county_code: number
  county_name: string
  lat: number
  lon: number
  latest_date: string
  latest_aqi: number
  latest_category: string
  has_forecast: boolean
}

export type Forecast = {
  county_code: number
  county_name: string
  forecast_date: string
  predicted_aqi: number
  category: string

  /* like += 1, -= 1, *= 1.5, etc. */
  expected_error: number
}

export type ZipResult = {
  zip: string
  /* center of the zip code */
  zip_lat: number
  zip_lon: number
  home_county_code: number
  home_county_name: string

  /* use nearest county for aqi */
  uses_nearest_county: boolean
  distance_km: number
  county: County
  forecast: Forecast | null
}

export async function getZip(zip: string): Promise<ZipResult | null> {
  "use cache"
  cacheLife("minutes")
  const response = await apiFetch(`/api/zip/${encodeURIComponent(zip)}`)

  if (response.status === 400 || response.status === 404) return null
  if (!response.ok) throw new Error(`API returned ${response.status}`)
  return response.json()
}

export async function getCounties(): Promise<County[]> {
  "use cache"
  cacheLife("minutes")
  const response = await apiFetch(`/api/counties`)
  if (!response.ok) throw new Error(`API returned ${response.status}`)
  return response.json()
}

/* one county's latest reading, or null if the API has no data for it */
export async function getCounty(countyCode: number): Promise<County | null> {
  "use cache"
  cacheLife("minutes")
  const response = await apiFetch(`/api/counties/${countyCode}`)
  if (response.status === 404) return null
  if (!response.ok) throw new Error(`API returned ${response.status}`)
  return response.json()
}

/* a county's forecast for the day after its latest reading, or null if it stopped reporting */
export async function getForecast(
  countyCode: number,
): Promise<Forecast | null> {
  "use cache"
  cacheLife("minutes")
  const response = await apiFetch(`/api/counties/${countyCode}/forecast`)
  if (response.status === 404) return null
  if (!response.ok) throw new Error(`API returned ${response.status}`)
  return response.json()
}

/* One day's reading. The API also sends its category name, but pages work that out
   from the AQI (getCategory), so it's dropped to keep the dashboard's payload small. */
export type HistoryPoint = {
  date: string
  aqi: number

  /* pollutant behind that day's AQI */
  driver: string
}

/* a county's daily readings from `start` (YYYY-MM-DD) on, oldest first; [] when the
   API has no history for it */
export async function getHistory(
  countyCode: number,
  start = "2015-01-01",
): Promise<HistoryPoint[]> {
  "use cache"
  cacheLife("minutes")
  const response = await apiFetch(
    `/api/counties/${countyCode}/history?start=${encodeURIComponent(start)}`,
  )

  if (response.status === 404) return []
  if (!response.ok) throw new Error(`API returned ${response.status}`)
  const { points } = await response.json()
  return compactHistory(points)
}

export type PollutantPoint = { date: string; aqi: number }

export type PollutantHistory = {
  county_code: number
  /* keyed by pollutant: "PM2.5", "Ozone", "PM10", "NO2", "CO", "SO2" */
  pollutants: Record<string, PollutantPoint[]>
  latest: Record<string, PollutantPoint>
  /* first day estimated from Google's hourly readings; days before it come from
     the county's EPA monitors. null when it's monitors only. */
  estimated_from: string | null
  /* the pollutant setting the newest day's AQI, when that day is estimated */
  main: string | null
}

/* daily AQI per pollutant for the last `days` days: Google estimates for every
   county, EPA monitors (AirNow, 2021 on) before them where the county has any */
export async function getPollutants(
  countyCode: number,
  days = 1826,
): Promise<PollutantHistory | null> {
  "use cache"
  cacheLife("minutes")
  const response = await apiFetch(
    `/api/counties/${countyCode}/pollutants?days=${days}`,
  )
  if (response.status === 404) return null
  if (!response.ok) throw new Error(`API returned ${response.status}`)
  return response.json()
}

export type MonitorReading = {
  site: string
  lat: number
  lon: number
  aqi: number
  pollutant: string
  county_code: number
}

/* every monitor's AQI on the newest day, for the map. Readings only change once a
   day (the Google sync), so this is cached for an hour: fewer chances to land on a
   cold API. The map streams in under Suspense, so it can wait out a cold start
   (loading the model and history) instead of failing at 10s and leaving the home
   page's map blank. */
export async function getMapPoints(): Promise<{
  date: string
  sites: MonitorReading[]
} | null> {
  "use cache"
  cacheLife("hours")
  const response = await apiFetch(`/api/map`, 30_000)
  if (response.status === 404) return null
  if (!response.ok) throw new Error(`API returned ${response.status}`)
  return response.json()
}

export type ModelScore = {
  /* typical miss in AQI points (mean absolute error) */
  mae: number
  rmse: number
  /* share of days forecast in the right AQI category, 0 to 1 */
  category_accuracy: number
  /* county-days scored */
  n: number
}

export type ModelInfo = {
  model: string
  target: string
  /* first and last held-out test day */
  test_period: [string, string]
  /* the model and each simple baseline, scored on the same test days */
  results: Record<string, ModelScore>
  /* how much smaller the model's typical miss is than the best baseline's, 0 to 1 */
  mae_improvement_vs_best_baseline: number
  overall_expected_error: number
}

/* how accurate the forecast model is, for the How it works page */
export async function getModelInfo(): Promise<ModelInfo> {
  const response = await apiFetch(`/api/model`)
  if (!response.ok) throw new Error(`API returned ${response.status}`)
  return response.json()
}

export type ComparedModel = {
  model: string
  /* one-line plain-language description */
  about: string
  mae: number
  category_accuracy: number
}

export type ModelComparison = {
  test_start: string
  test_end: string
  n_test_days: number
  models: ComparedModel[]
}

/* every model type that was tried, scored on the same test days; null if the comparison wasn't run */
export async function getModelComparison(): Promise<ModelComparison | null> {
  const response = await apiFetch(`/api/models/comparison`)
  if (response.status === 404) return null
  if (!response.ok) throw new Error(`API returned ${response.status}`)
  return response.json()
}
