import { describe, expect, it } from "vitest"
import type { Forecast, HistoryPoint } from "../../lib/api"
import {
  addDays,
  chartPoints,
  forecastTitle,
  isLoneReading,
  measuredPoints,
  NO_READING,
  rangeStart,
} from "./timeline"

const day = (date: string, aqi: number): HistoryPoint => ({
  date,
  aqi,
  driver: "",
})

/* Every day from `from` to `to` with AQI 40, except the `skip` ones */
function history(from: string, to: string, skip: string[] = []) {
  const out: HistoryPoint[] = []
  for (let d = from; d <= to; d = addDays(d, 1))
    if (!skip.includes(d)) out.push(day(d, 40))
  return out
}

const forecast = (date: string, aqi: number): Forecast => ({
  county_code: 1,
  county_name: "",
  forecast_date: date,
  predicted_aqi: aqi,
  category: "",
  expected_error: 8,
})

describe("forecastTitle", () => {
  it("never reads 'The next ' with no forecast", () => {
    expect(forecastTitle(0)).toBe("Recent air quality")
  })

  it("counts the forecast days", () => {
    expect(forecastTitle(1)).toBe("The next day")
    expect(forecastTitle(3)).toBe("The next three days")
    expect(forecastTitle(7)).toBe("The next 7 days")
  })
})

describe("measuredPoints, daily", () => {
  it("leaves an empty spot for each missing day", () => {
    const data = history("2026-12-03", "2026-12-09", [
      "2026-12-05",
      "2026-12-06",
      "2026-12-07",
    ])
    const points = measuredPoints(data, "1W")
    expect(points.map((p) => p.date)).toEqual([
      "2026-12-03",
      "2026-12-04",
      "2026-12-05",
      "2026-12-06",
      "2026-12-07",
      "2026-12-08",
      "2026-12-09",
    ])
    expect(points[2]).toMatchObject({ kind: NO_READING })
    expect(points[2].aqi).toBeUndefined()
    expect(points[5].aqi).toBe(40)
  })

  it("starts at the first reading when history is shorter than the range", () => {
    const points = measuredPoints(history("2026-12-07", "2026-12-09"), "1M")
    expect(points).toHaveLength(3)
  })
})

describe("measuredPoints, weekly", () => {
  it("keeps an empty week as a gap", () => {
    const data = history("2025-12-10", "2026-12-09").filter(
      (d) => d.date < "2026-11-01" || d.date > "2026-11-20",
    )
    const points = measuredPoints(data, "1Y")
    // 52 full weeks, then the latest day
    expect(points).toHaveLength(53)
    expect(points.some((p) => p.kind === NO_READING)).toBe(true)
    expect(points.at(-1)).toMatchObject({ date: "2026-12-09", aqi: 40 })
  })
})

describe("measuredPoints, monthly (5Y)", () => {
  it("starts on a whole month, not a partial one", () => {
    expect(rangeStart("2026-12-09", "5Y")).toBe("2022-01-01")
    const points = measuredPoints(history("2021-12-01", "2026-12-09"), "5Y")
    expect(points[0]).toMatchObject({
      date: "2022-01-01",
      label: "January 2022",
    })
  })

  it("keeps a month without readings as a gap", () => {
    const data = history("2021-06-01", "2026-12-09").filter(
      (d) => !d.date.startsWith("2024-03"),
    )
    const points = measuredPoints(data, "5Y")
    const march = points.find((p) => p.date === "2024-03-01")
    expect(march).toMatchObject({ kind: NO_READING })
    expect(march?.aqi).toBeUndefined()
  })
})

describe("chartPoints", () => {
  it("adds the forecast after the latest reading, which starts the dashed line", () => {
    const points = chartPoints(history("2026-12-03", "2026-12-09"), "1W", [
      forecast("2026-12-10", 43),
    ])
    expect(points.at(-2)).toMatchObject({ date: "2026-12-09", forecast: 40 })
    expect(points.at(-1)).toMatchObject({
      date: "2026-12-10",
      forecast: 43,
      range: [35, 51],
    })
  })

  it("leaves the days between a stale reading and the forecast empty", () => {
    const points = chartPoints(history("2026-12-01", "2026-12-04"), "1W", [
      forecast("2026-12-07", 43),
    ])
    expect(points.map((p) => p.date).slice(-3)).toEqual([
      "2026-12-05",
      "2026-12-06",
      "2026-12-07",
    ])
  })
})

describe("isLoneReading", () => {
  it("finds a reading between two gaps", () => {
    const points = measuredPoints(
      history("2026-12-03", "2026-12-09", ["2026-12-04", "2026-12-06"]),
      "1W",
    )
    expect(isLoneReading(points, 2)).toBe(true)
    expect(isLoneReading(points, 0)).toBe(true)
    expect(isLoneReading(points, 5)).toBe(false)
  })
})
