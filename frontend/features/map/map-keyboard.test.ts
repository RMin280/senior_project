import { describe, expect, it } from "vitest"
import { labelShift, nextDot } from "./map-keyboard"

const dots = [
  { site: "El Paso", lat: 31.8, lon: -106.4 },
  { site: "Midland", lat: 32.0, lon: -102.1 },
  { site: "Amarillo", lat: 35.2, lon: -101.8 },
  { site: "Dallas", lat: 32.8, lon: -96.8 },
  { site: "Houston", lat: 29.8, lon: -95.4 },
]

describe("nextDot", () => {
  it("moves to the nearest dot in the arrow's direction", () => {
    expect(nextDot(dots, "El Paso", "right")).toBe("Midland")
    expect(nextDot(dots, "Midland", "up")).toBe("Amarillo")
    expect(nextDot(dots, "Dallas", "down")).toBe("Houston")
    expect(nextDot(dots, "Midland", "right")).toBe("Dallas")
  })

  it("stops at the edge", () => {
    expect(nextDot(dots, "El Paso", "left")).toBeUndefined()
  })

  it("falls back to a dot off the axis when none is ahead", () => {
    // Nothing within 45 degrees above El Paso: the nearest dot that's higher
    expect(nextDot(dots, "El Paso", "up")).toBe("Midland")
    expect(nextDot(dots, "Amarillo", "down")).toBe("Midland")
  })
})

describe("labelShift", () => {
  const box = { left: 0, right: 390 }

  it("leaves a label that fits", () => {
    expect(labelShift({ left: 100, right: 200 }, box)).toBe(0)
  })

  it("slides a label clipped on the left back in", () => {
    expect(labelShift({ left: -40, right: 80 }, box)).toBe(46)
  })

  it("slides a label clipped on the right back in", () => {
    expect(labelShift({ left: 330, right: 420 }, box)).toBe(-36)
  })
})
