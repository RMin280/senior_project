import type { ChangeEvent } from "react"

/* A ZIP as typed or pasted (" 75201 ", "75201-1234" keeps only its first five digits
   when it's a ZIP+4): digits only. Longer runs of digits are kept whole, so "123456"
   fails the 5-digit check instead of quietly becoming another ZIP. */
export function cleanZip(raw: string) {
  const text = raw.trim()
  const zipPlus4 = /^(\d{5})[\s-]+\d{4}$/.exec(text)
  if (zipPlus4) return zipPlus4[1]
  return text.replace(/\D/g, "")
}

/* The browser's check on the box; spaces are allowed around the digits so a
   pasted value submits (the page strips them) even before the page's script runs */
export const ZIP_PATTERN = "\\s*[0-9]{5}\\s*"

/* The box's onChange: keeps only the digits as the visitor types or pastes */
export function keepZipDigits(event: ChangeEvent<HTMLInputElement>) {
  const input = event.currentTarget
  const clean = cleanZip(input.value)
  if (clean !== input.value) input.value = clean
}
