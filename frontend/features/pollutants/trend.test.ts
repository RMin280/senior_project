import { describe, expect, it } from "vitest"
import { dailySpots, trendWindow } from "./trend"

describe("dailySpots", () => {
  it("leaves out the AQI on missing days", () => {
    const spots = dailySpots(
      [
        { date: "2026-12-04", aqi: 30 },
        { date: "2026-12-08", aqi: 50 },
      ],
      "2026-12-03",
      "2026-12-09",
    )
    expect(spots).toHaveLength(7)
    expect(spots.map((s) => s.aqi)).toEqual([
      undefined,
      30,
      undefined,
      undefined,
      undefined,
      50,
      undefined,
    ])
  })
})

describe("trendWindow", () => {
  it("spans every pollutant's readings", () => {
    expect(
      trendWindow([
        [
          { date: "2026-11-10", aqi: 1 },
          { date: "2026-12-08", aqi: 1 },
        ],
        [
          { date: "2026-12-02", aqi: 1 },
          { date: "2026-12-09", aqi: 1 },
        ],
        [],
      ]),
    ).toEqual({ start: "2026-11-10", end: "2026-12-09" })
  })

  it("is null with no readings", () => {
    expect(trendWindow([[], []])).toBeNull()
  })
})
