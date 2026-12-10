import type { PollutantPoint } from "../../lib/api"

const DAY_MS = 24 * 60 * 60 * 1000

const addDays = (date: string, n: number) =>
  new Date(Date.parse(date) + n * DAY_MS).toISOString().slice(0, 10)

/* One spot per calendar day from `start` to `end`, `aqi` left out on days without a
   reading, so a sparkline shows gaps where days are missing (and every pollutant's
   line spans the same days) instead of drawing its readings evenly spaced */
export function dailySpots(
  points: PollutantPoint[],
  start: string,
  end: string,
): { date: string; aqi?: number }[] {
  const byDate = new Map(points.map((p) => [p.date, p.aqi]))
  const spots: { date: string; aqi?: number }[] = []
  for (let date = start; date <= end; date = addDays(date, 1)) {
    const aqi = byDate.get(date)
    spots.push(aqi === undefined ? { date } : { date, aqi })
  }
  return spots
}

/* The days every pollutant's sparkline spans: the earliest reading to the newest */
export function trendWindow(series: PollutantPoint[][]) {
  const dates = series.flatMap((points) =>
    points.length ? [points[0].date, points[points.length - 1].date] : [],
  )
  if (dates.length === 0) return null
  dates.sort()
  return { start: dates[0], end: dates[dates.length - 1] }
}
