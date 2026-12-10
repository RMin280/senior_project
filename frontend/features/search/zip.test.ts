import { describe, expect, it } from "vitest"
import { cleanZip, ZIP_PATTERN } from "./zip"

describe("cleanZip", () => {
  it("trims a pasted ZIP instead of cutting it off", () => {
    expect(cleanZip(" 75201 ")).toBe("75201")
    expect(cleanZip("\t75201\n")).toBe("75201")
  })

  it("drops non-digits", () => {
    expect(cleanZip("75 201")).toBe("75201")
    expect(cleanZip("TX 75201")).toBe("75201")
  })

  it("keeps the ZIP of a ZIP+4", () => {
    expect(cleanZip("75201-1234")).toBe("75201")
  })

  it("does not truncate a 6-digit value", () => {
    expect(cleanZip("123456")).toBe("123456")
  })
})

describe("ZIP_PATTERN", () => {
  const matches = (value: string) =>
    new RegExp(`^(?:${ZIP_PATTERN})$`, "v").test(value)

  it("accepts five digits with spaces around them", () => {
    expect(matches("75201")).toBe(true)
    expect(matches(" 75201 ")).toBe(true)
  })

  it("rejects other lengths and letters", () => {
    expect(matches("7520")).toBe(false)
    expect(matches("123456")).toBe(false)
    expect(matches("abcde")).toBe(false)
  })
})
