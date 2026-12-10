import { describe, expect, it } from "vitest"
import { isTexasZipRange, isZipFormat, zipNotFoundReason } from "./zip"

describe("isZipFormat", () => {
  it("takes exactly five ASCII digits", () => {
    expect(isZipFormat("78701")).toBe(true)
    expect(isZipFormat("7870")).toBe(false)
    expect(isZipFormat("787011")).toBe(false)
    expect(isZipFormat("abcde")).toBe(false)
    // full-width digits match \d in some engines, not here
    expect(isZipFormat("７８７０１")).toBe(false)
  })
})

describe("isTexasZipRange", () => {
  it("accepts Texas prefixes", () => {
    for (const zip of [
      "75201",
      "77002",
      "79901",
      "73301",
      "73949",
      "88430",
      "88510",
    ])
      expect(isTexasZipRange(zip)).toBe(true)
  })

  it("rejects other states and non-ZIPs", () => {
    for (const zip of ["00000", "90210", "10001", "74999", "80000", "abc", ""])
      expect(isTexasZipRange(zip)).toBe(false)
  })
})

describe("zipNotFoundReason", () => {
  it("tells bad input from a ZIP outside Texas", () => {
    expect(zipNotFoundReason("abcde")).toBe("format")
    expect(zipNotFoundReason("123")).toBe("format")
    expect(zipNotFoundReason("90210")).toBe("not-texas")
  })
})
