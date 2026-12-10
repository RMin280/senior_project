import { describe, expect, it } from "vitest"
import { compactHistory } from "./history"

describe("compactHistory", () => {
  it("keeps only date, AQI and driver", () => {
    const points = [
      { date: "2026-12-09", aqi: 64, category: "Moderate", driver: "PM2.5" },
    ]
    expect(compactHistory(points)).toEqual([
      { date: "2026-12-09", aqi: 64, driver: "PM2.5" },
    ])
  })
})
