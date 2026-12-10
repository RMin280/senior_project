import type { HistoryPoint } from "./api"

/* Keeps only the fields the pages use, so ~10 years of days stay small when they're
   sent to the browser. Takes the API's points, which also carry a category name. */
export function compactHistory(
  points: (HistoryPoint & Record<string, unknown>)[],
): HistoryPoint[] {
  return points.map(({ date, aqi, driver }) => ({ date, aqi, driver }))
}
