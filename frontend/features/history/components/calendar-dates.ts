/* "2026-03-05" dates compare as strings, so clamping is a string compare. A typed
   date outside the data (2014, or next year) goes to the nearest day that has some. */
export function clampDate(date: string, min: string, max: string) {
  if (date < min) return min
  if (date > max) return max
  return date
}

/* How a calendar day is read out: "December 9, 2026", the month the grid shows
   visually from its heading */
export function spokenDate(date: string) {
  return new Date(date).toLocaleDateString("en-US", {
    month: "long",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  })
}
