import type { Forecast, HistoryPoint } from "../../lib/api"
import { formatApiDate } from "../../lib/utils"

/* The timeline chart's data: one spot per day (or per week or month in the long ranges)
   on an even calendar, so days without a reading leave a visible gap in the line
   instead of the readings on either side being drawn as neighbors. */

// Time ranges: days shown, and how long ranges are averaged so the line stays readable
export const ranges = {
  "1W": { days: 7 },
  "1M": { days: 30 },
  "3M": { days: 90 },
  "1Y": { days: 365, group: "week" },
  "5Y": { days: 1826, group: "month" },
} as const
export type Range = keyof typeof ranges

/* One spot on the chart. Measured spots have `aqi`; the forecast days have `forecast`
   and `range`; a day (week, month) without a reading has neither. The latest measured
   day carries both, so the dashed line and the band start from it. `label` and `kind`
   are what the readout says about it. */
export type ChartPoint = {
  date: string
  label: string
  kind: string
  aqi?: number
  forecast?: number
  range?: [number, number]
}

const COUNT = ["day", "two days", "three days", "four days", "five days"]

/* The section's title: "The next day", "The next three days"; with no forecast, what
   the chart still shows */
export function forecastTitle(dayCount: number) {
  if (dayCount === 0) return "Recent air quality"
  return `The next ${COUNT[dayCount - 1] ?? `${dayCount} days`}`
}

const DAY_MS = 24 * 60 * 60 * 1000

export const NO_READING = "no reading"

/* "2026-12-09" plus n days, in the same format */
export function addDays(date: string, n: number) {
  return new Date(Date.parse(date) + n * DAY_MS).toISOString().slice(0, 10)
}

const daysBetween = (from: string, to: string) =>
  Math.round((Date.parse(to) - Date.parse(from)) / DAY_MS)

const dayLabel = (date: string) =>
  formatApiDate(date, { weekday: "short", month: "short", day: "numeric" })

/* First day the range shows. The 5Y range is averaged by calendar month, so it starts
   on the 1st of a month (the one after the cutoff) instead of a partial month. */
export function rangeStart(latest: string, range: Range) {
  const start = addDays(latest, -ranges[range].days + 1)
  if (range !== "5Y" || start.endsWith("-01")) return start
  const [year, month] = start.split("-").map(Number)
  return new Date(Date.UTC(year, month, 1)).toISOString().slice(0, 10)
}

/* The range's measured days, or for 1Y/5Y their weekly/monthly averages, with an empty
   spot for each day (week, month) that has no reading. The latest day always stays as
   itself, so the forecast starts from a real reading. */
export function measuredPoints(
  history: HistoryPoint[],
  range: Range,
): ChartPoint[] {
  const group = "group" in ranges[range] ? ranges[range].group : undefined
  const latest = history[history.length - 1]
  const start = rangeStart(latest.date, range)
  const shown = history.filter((day) => day.date >= start)
  // From the first reading in the range, not the range's start: a county whose history
  // is shorter than the range just shows what it has
  const first = shown[0].date
  const latestPoint: ChartPoint = {
    date: latest.date,
    aqi: latest.aqi,
    label: dayLabel(latest.date),
    kind: "measured",
  }

  if (!group) {
    const byDate = new Map(shown.map((d) => [d.date, d]))
    return Array.from(
      { length: daysBetween(first, latest.date) + 1 },
      (_, i) => {
        const date = addDays(first, i)
        const day = byDate.get(date)
        return day
          ? { date, aqi: day.aqi, label: dayLabel(date), kind: "measured" }
          : { date, label: dayLabel(date), kind: NO_READING }
      },
    )
  }

  // Buckets, every one from the first reading's to the latest day's (empty ones too):
  // calendar months, or weeks counted back from the latest day
  const before = shown.slice(0, -1)
  const buckets: { date: string; days: HistoryPoint[] }[] = []
  if (group === "month") {
    const monthOf = (date: string) => date.slice(0, 7)
    let month = monthOf(first)
    const lastMonth = before.length
      ? monthOf(before[before.length - 1].date)
      : ""
    while (month <= lastMonth) {
      buckets.push({ date: `${month}-01`, days: [] })
      const [y, m] = month.split("-").map(Number)
      month = new Date(Date.UTC(y, m, 1)).toISOString().slice(0, 7)
    }
    const index = new Map(buckets.map((b, i) => [b.date.slice(0, 7), i]))
    for (const d of before) buckets[index.get(monthOf(d.date))!].days.push(d)
  } else {
    // Week k holds the 7 days ending k weeks before the day before the latest
    const weekOf = (date: string) =>
      Math.floor((daysBetween(date, latest.date) - 1) / 7)
    const weeks = before.length ? weekOf(first) + 1 : 0
    for (let k = weeks - 1; k >= 0; k--) {
      buckets.push({ date: addDays(latest.date, -7 * (k + 1)), days: [] })
    }
    for (const d of before) buckets[weeks - 1 - weekOf(d.date)].days.push(d)
  }

  const averaged = buckets.map(({ date, days }): ChartPoint => {
    const label =
      group === "month"
        ? formatApiDate(date, { month: "long", year: "numeric" })
        : `Week of ${formatApiDate(date, { month: "short", day: "numeric", year: "numeric" })}`
    if (days.length === 0) return { date, label, kind: NO_READING }
    return {
      date,
      aqi: Math.round(days.reduce((sum, d) => sum + d.aqi, 0) / days.length),
      label,
      kind: group === "month" ? "monthly average" : "weekly average",
    }
  })
  return [...averaged, latestPoint]
}

/* The measured spots, then the forecast days after them. On the daily ranges, days
   between the latest reading and the first forecast day are empty spots too. */
export function chartPoints(
  history: HistoryPoint[],
  range: Range,
  forecastDays: Forecast[],
) {
  const points = measuredPoints(history, range)
  if (forecastDays.length === 0) return points
  const last = points[points.length - 1]
  last.forecast = last.aqi
  last.range = [last.aqi!, last.aqi!]
  const daily = !("group" in ranges[range])
  let previous = last.date
  for (const day of forecastDays) {
    if (daily) {
      for (
        let d = addDays(previous, 1);
        d < day.forecast_date;
        d = addDays(d, 1)
      )
        points.push({ date: d, label: dayLabel(d), kind: NO_READING })
    }
    const value = day.predicted_aqi
    const err = Math.round(day.expected_error)
    const [lo, hi] = [Math.max(0, value - err), value + err]
    points.push({
      date: day.forecast_date,
      forecast: value,
      range: [lo, hi],
      label: dayLabel(day.forecast_date),
      kind: `forecast, likely ${lo} to ${hi}`,
    })
    previous = day.forecast_date
  }
  return points
}

/* Whether the spot at `i` has a reading but neither neighbor does: a line can't draw
   it, so it needs a dot of its own */
export function isLoneReading(points: ChartPoint[], i: number) {
  return (
    points[i]?.aqi !== undefined &&
    points[i - 1]?.aqi === undefined &&
    points[i + 1]?.aqi === undefined
  )
}
