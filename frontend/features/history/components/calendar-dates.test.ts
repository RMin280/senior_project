import { describe, expect, it } from "vitest"
import { clampDate, spokenDate } from "./calendar-dates"

describe("clampDate", () => {
  const [min, max] = ["2015-01-01", "2026-12-10"]

  it("keeps dates inside the data", () => {
    expect(clampDate("2020-06-01", min, max)).toBe("2020-06-01")
  })

  it("moves dates before or after the data to its ends", () => {
    expect(clampDate("2014-06-01", min, max)).toBe(min)
    expect(clampDate("2027-03-01", min, max)).toBe(max)
  })
})

describe("spokenDate", () => {
  it("names the month, so a day button isn't just a number", () => {
    expect(spokenDate("2026-12-09")).toBe("December 9, 2026")
  })
})
