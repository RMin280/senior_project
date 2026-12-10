/* Keyboard and layout helpers for the heatmap, kept free of Leaflet so they can be tested */

export type Direction = "up" | "down" | "left" | "right"

type Dot = { site: string; lat: number; lon: number }

/* The dot an arrow key moves to: the nearest one in that direction, preferring dots
   within 45 degrees of it (so Right goes right, not mostly up), else the nearest one
   anywhere on that side. undefined at the edge of the map. */
export function nextDot(dots: Dot[], from: string, direction: Direction) {
  const start = dots.find((d) => d.site === from)
  if (!start) return dots[0]?.site
  // Longitude degrees shrink with latitude; close enough to compare across Texas
  const lonScale = Math.cos((start.lat * Math.PI) / 180)
  let best: { site: string; score: number } | undefined
  for (const d of dots) {
    if (d.site === from) continue
    const dx = (d.lon - start.lon) * lonScale
    const dy = d.lat - start.lat
    const [along, across] =
      direction === "right"
        ? [dx, dy]
        : direction === "left"
          ? [-dx, dy]
          : direction === "up"
            ? [dy, dx]
            : [-dy, dx]
    if (along <= 0) continue
    const distance = Math.hypot(along, across)
    // Off-axis dots count as farther, so they're picked only when nothing is ahead
    const score = Math.abs(across) <= along ? distance : distance + 1000
    if (!best || score < best.score) best = { site: d.site, score }
  }
  return best?.site
}

/* How far to slide a label (in px) so it stays inside `box`, with a small margin.
   0 when it already fits; a label wider than the box keeps its left edge in. */
export function labelShift(
  label: { left: number; right: number },
  box: { left: number; right: number },
  margin = 6,
) {
  const minLeft = box.left + margin
  const maxRight = box.right - margin
  if (label.left < minLeft) return minLeft - label.left
  if (label.right > maxRight)
    return Math.max(maxRight - label.right, minLeft - label.left)
  return 0
}

export const ARROWS: Record<string, Direction> = {
  ArrowUp: "up",
  ArrowDown: "down",
  ArrowLeft: "left",
  ArrowRight: "right",
}
