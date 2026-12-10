"use client"

import { useEffect, useId, useRef, useState, useTransition } from "react"
import { usePathname, useRouter } from "next/navigation"
import type { CircleMarker, CircleMarkerOptions, Marker } from "leaflet"
import "leaflet/dist/leaflet.css"
import { categories, getCategory } from "@/lib/aqi"
import type { MonitorReading } from "@/lib/api"
import { cn, distanceMiles, splitMonitorName } from "@/lib/utils"
import { ARROWS, labelShift, nextDot } from "../map-keyboard"

type Pin = { lat: number; lon: number; label: string; countyCode: number }

type AqiHeatmapProps = {
  sites: MonitorReading[]
  /* the searched zip code: its county's dot is labeled with it, and is the focus
     (largest, with a pulsing ring) until another dot is picked */
  pin?: Pin
  /* name of the monitor picked on the map, which takes the focus */
  selected?: string
  /* The dashboard's look: no street tiles, Texas in white under a soft haze, the
     neighboring states as faint outlines, and a fixed view (no zoom or drag, so the page
     scrolls past it). The dots still open a monitor. */
  plain?: boolean
  /* With `plain`: a still picture of today's readings (the home page), Texas fitted
     to its box, and dots that don't respond to hover or clicks */
  preview?: boolean
}

// Texas bounding box, a little padded
const BOUNDS = { west: -107, east: -93.3, south: 25.6, north: 36.7 }
const GRID_W = 360
// Past this distance from every monitor, the color fades out (we don't know the air there)
const FADE_START_MILES = 37
const FADE_END_MILES = 112
// Each spot on the map blends only its nearest monitors, closer ones counting much more
// (1/distance^POWER). Blending all of them let far-away readings wash out a local one.
const NEAREST = 6
const POWER = 3

// Monitor dots. On the full map they start small at the statewide view, so the shading
// and city names read first, and reach full size by zoom 9; the dashboard's fixed map
// keeps them full size. The one the side panel shows is the largest.
const DOT: CircleMarkerOptions = { radius: 6, weight: 2, color: "#ffffff" }
function dotStyle(zoom?: number): CircleMarkerOptions {
  if (zoom === undefined) return DOT
  const t = Math.min(1, Math.max(0, (zoom - 5) / 4))
  return { radius: 2.6 + 3.4 * t, weight: 0.8 + 1.2 * t, color: "#ffffff" }
}
// Each dot's click target, an invisible circle that stays easy to hit however small
// the dot is drawn
const HIT_RADIUS = 10
const FOCUS_DOT: CircleMarkerOptions = {
  radius: 13,
  weight: 3.5,
  color: "#10201a",
}
// Miles per degree of latitude
const MILES_PER_DEGREE = 69.09

/* Web Mercator so the image lines up with the map tiles */
const mercY = (lat: number) =>
  Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))
const invMercY = (y: number) => (360 / Math.PI) * Math.atan(Math.exp(y)) - 90

const escapeHtml = (text: string) =>
  text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)

function hexToRgb(hex: string): [number, number, number] {
  const n = parseInt(hex.replace("#", ""), 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}

/* AQI -> its category's color from globals.css, in solid steps like the legend.
   Blending between categories gave in-between values muddy olive tones. */
function makeColorScale() {
  const style = getComputedStyle(document.documentElement)
  const colors = categories.map((c) =>
    hexToRgb(style.getPropertyValue(`--aqi-${c.key}`).trim() || "#888888"),
  )
  return (aqi: number) => colors[getCategory(Math.round(aqi)).index]
}

/* Inverse-distance-weighted AQI surface from the nearest monitors, clipped to the Texas outline */
function drawSurface(
  sites: MonitorReading[],
  outline: number[][][],
  blur: number,
) {
  const yTop = mercY(BOUNDS.north)
  const yBottom = mercY(BOUNDS.south)
  const gridH = Math.round(
    (GRID_W * (yTop - yBottom)) /
      (((BOUNDS.east - BOUNDS.west) * Math.PI) / 180),
  )
  const colorOf = makeColorScale()

  const surface = document.createElement("canvas")
  surface.width = GRID_W
  surface.height = gridH
  const ctx = surface.getContext("2d")!
  const image = ctx.createImageData(GRID_W, gridH)
  // The NEAREST closest monitors to the current spot, sorted by squared distance
  const dist = new Float64Array(NEAREST)
  const aqi = new Float64Array(NEAREST)
  const siteLat = Float64Array.from(sites, (s) => s.lat)
  const siteLon = Float64Array.from(sites, (s) => s.lon)

  // ~120k spots x 254 counties: a flat-earth distance (scaled by the row's latitude)
  // instead of haversine keeps this ~100ms instead of ~600ms, within 1% across Texas
  for (let row = 0; row < gridH; row++) {
    const lat = invMercY(yTop - ((row + 0.5) / gridH) * (yTop - yBottom))
    const lonScale = Math.cos((lat * Math.PI) / 180)
    for (let col = 0; col < GRID_W; col++) {
      const lon =
        BOUNDS.west + ((col + 0.5) / GRID_W) * (BOUNDS.east - BOUNDS.west)
      dist.fill(Infinity)
      for (let i = 0; i < siteLat.length; i++) {
        const dx = (lon - siteLon[i]) * lonScale
        const dy = lat - siteLat[i]
        const d = dx * dx + dy * dy
        if (d >= dist[NEAREST - 1]) continue
        // Insert, keeping the list sorted
        let k = NEAREST - 1
        for (; k > 0 && dist[k - 1] > d; k--) {
          dist[k] = dist[k - 1]
          aqi[k] = aqi[k - 1]
        }
        dist[k] = d
        aqi[k] = sites[i].aqi
      }
      let weight = 0
      let total = 0
      for (let k = 0; k < NEAREST && dist[k] < Infinity; k++) {
        const miles = Math.max(Math.sqrt(dist[k]) * MILES_PER_DEGREE, 1)
        const w = 1 / miles ** POWER
        weight += w
        total += w * aqi[k]
      }
      const nearest = Math.sqrt(dist[0]) * MILES_PER_DEGREE
      const fade =
        nearest <= FADE_START_MILES
          ? 1
          : Math.max(
              0,
              1 -
                (nearest - FADE_START_MILES) /
                  (FADE_END_MILES - FADE_START_MILES),
            )
      const [r, g, b] = colorOf(total / weight)
      const i = (row * GRID_W + col) * 4
      image.data[i] = r
      image.data[i + 1] = g
      image.data[i + 2] = b
      image.data[i + 3] = Math.round(190 * (0.25 + 0.75 * fade))
    }
  }
  ctx.putImageData(image, 0, 0)

  // Keep only the part inside Texas
  const clipped = document.createElement("canvas")
  clipped.width = GRID_W
  clipped.height = gridH
  const out = clipped.getContext("2d")!
  out.beginPath()
  for (const ring of outline) {
    ring.forEach(([lon, lat], k) => {
      const x = ((lon - BOUNDS.west) / (BOUNDS.east - BOUNDS.west)) * GRID_W
      const y = ((yTop - mercY(lat)) / (yTop - yBottom)) * gridH
      if (k === 0) out.moveTo(x, y)
      else out.lineTo(x, y)
    })
    out.closePath()
  }
  out.clip()
  // Blur softens the edges between categories (a lot more on the plain map, so areas blend)
  out.filter = `blur(${blur}px)`
  out.drawImage(surface, 0, 0)
  return clipped.toDataURL()
}

/** Map of Texas colored by the latest AQI at each monitor, blended in between. */
export function AqiHeatmap({
  sites,
  pin,
  selected,
  plain = false,
  preview = false,
}: AqiHeatmapProps) {
  const container = useRef<HTMLDivElement>(null)
  const router = useRouter()
  const pathname = usePathname()
  // Opening a monitor waits on the server; show that the click registered
  const [opening, startTransition] = useTransition()
  const [dots, setDots] = useState<{
    byName: Map<string, CircleMarker>
    /* the searched ZIP's dot, and the ZIP */
    home?: string
    zip?: string
    /* the label and the pulsing ring that mark the focused dot */
    label?: Marker
    pulse: Marker
    /* sizes every dot for the map's zoom, the focused one largest */
    restyle: () => void
    /* keeps the label inside the map */
    fitLabel: () => void
    /* moves the keyboard's one tab stop onto a dot */
    setTabStop: (site?: string) => void
  }>()
  // The focused dot's name, for restyling on zoom
  const focusRef = useRef<string | undefined>(undefined)
  // The outline (or Leaflet) failed to load, so there's no map to show
  const [failed, setFailed] = useState(false)
  const id = useId()

  // Picking a monitor re-renders the page, which passes new copies of these
  // props. Rebuild the map only when their contents change, so it keeps its zoom.
  const sitesJson = JSON.stringify(sites)
  const pinJson = JSON.stringify(pin ?? null)

  useEffect(() => {
    const sites: MonitorReading[] = JSON.parse(sitesJson)
    const pin: Pin | null = JSON.parse(pinJson)
    let map: import("leaflet").Map | undefined
    let cancelled = false

    async function setup() {
      const L = (await import("leaflet")).default
      const [outline, neighbors] = await Promise.all([
        fetch("/texas.json").then((r) => r.json()),
        plain ? fetch("/neighbors.json").then((r) => r.json()) : null,
      ])
      if (cancelled || !container.current) return

      map = L.map(container.current, {
        zoomControl: false,
        scrollWheelZoom: !plain,
        attributionControl: !plain,
        ...(plain && {
          dragging: false,
          touchZoom: false,
          doubleClickZoom: false,
          boxZoom: false,
          keyboard: false,
          // Fractional zoom, so Texas fills its box instead of snapping a size smaller
          zoomSnap: 0.1,
        }),
      })
      // A view must be set before vector layers are added
      map.fitBounds(
        [
          [25.8, -106.7],
          [36.5, -93.5],
        ],
        preview
          ? { padding: [12, 12] }
          : plain
            ? // Wide screens: clear of the nav pill above and the card's overlap on the left
              window.innerWidth >= 1024
              ? { paddingTopLeft: [48, 112], paddingBottomRight: [64, 64] }
              : { padding: [16, 16] }
            : { paddingTopLeft: [window.innerWidth >= 1024 ? 440 : 0, 0] },
      )
      // fitBounds centers Texas; on wide screens pin its west tip near the card instead,
      // so the spare width goes to the neighbors on the right, not a gap by the card
      if (plain && !preview && window.innerWidth >= 1024) {
        const westX = map.latLngToContainerPoint([31.8, -106.65]).x
        map.panBy([westX - 72, 0], { animate: false })
      }
      // No +/- buttons (zoomControl above): scroll, pinch and double-click still zoom
      if (!plain) {
        L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
          maxZoom: 12,
          attribution:
            '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
        }).addTo(map)
      } else {
        L.geoJSON(neighbors, {
          style: { color: "#56665e", weight: 1, fill: false, opacity: 0.45 },
          interactive: false,
        }).addTo(map)
        // The state lit in white, in its own pane under the haze (overlays are z-index 400)
        map.createPane("land").style.zIndex = "350"
        L.geoJSON(outline, {
          pane: "land",
          style: { stroke: false, fillColor: "#ffffff", fillOpacity: 1 },
          interactive: false,
        }).addTo(map)
      }

      const rings: number[][][] = outline.geometry.coordinates.map(
        (polygon: number[][][]) => polygon[0],
      )
      if (sites.length > 0) {
        L.imageOverlay(
          drawSurface(sites, rings, plain ? 7 : 1.5),
          [
            [BOUNDS.south, BOUNDS.west],
            [BOUNDS.north, BOUNDS.east],
          ],
          {
            opacity: plain ? 0.6 : 0.85,
            interactive: false,
            className: "aqi-haze",
          },
        ).addTo(map)
      }
      L.geoJSON(outline, {
        style: plain
          ? { color: "#56665e", weight: 1.25, fill: false, opacity: 0.55 }
          : { color: "#2f7d57", weight: 1.5, fill: false, opacity: 0.6 },
        interactive: false,
      }).addTo(map)

      // Each monitor: a small dot with its reading on hover. Clicking one
      // shows that monitor in the side panel (?site=<name>).
      const style = getComputedStyle(document.documentElement)
      const byName = new Map<string, CircleMarker>()
      const keyed: {
        site: string
        lat: number
        lon: number
        el: HTMLElement
      }[] = []
      for (const s of sites) {
        const category = getCategory(s.aqi)
        const open = () =>
          startTransition(() =>
            router.push(`${pathname}?site=${encodeURIComponent(s.site)}`, {
              scroll: false,
            }),
          )
        const dot = L.circleMarker([s.lat, s.lon], {
          ...DOT,
          fillColor: style.getPropertyValue(`--aqi-${category.key}`).trim(),
          fillOpacity: 1,
          interactive: false,
        }).addTo(map)
        byName.set(s.site, dot)
        if (preview) continue

        // The dot's click target and tooltip, on an invisible circle over it
        const hit = L.circleMarker([s.lat, s.lon], {
          radius: HIT_RADIUS,
          stroke: false,
          fillOpacity: 0,
        })
          .bindTooltip(
            `<b>${escapeHtml(s.site)}</b><br>AQI ${s.aqi} · ${category.name}<br><span style="opacity:.7">${escapeHtml(s.pollutant)}</span>`,
          )
          .on("click", open)
          .addTo(map)

        // Keyboard: on the full map the dots are one stop in the Tab order (a roving
        // tabindex): Tab reaches the focused dot, the arrow keys move to the nearest dot
        // that way, Enter opens it, and its reading shows while it has focus. The
        // dashboard's map is a picture to the keyboard (its page lists the same data).
        const el = hit.getElement() as HTMLElement | undefined
        if (!el) continue
        if (plain) {
          el.setAttribute("tabindex", "-1")
          el.setAttribute("aria-hidden", "true")
          continue
        }
        keyed.push({ site: s.site, lat: s.lat, lon: s.lon, el })
        el.setAttribute("tabindex", "-1")
        el.setAttribute("role", "button")
        el.setAttribute(
          "aria-label",
          `${s.site}: AQI ${s.aqi}, ${category.name}. Show details`,
        )
        el.addEventListener("focus", () => {
          hit.openTooltip()
          setTabStop(s.site)
        })
        el.addEventListener("blur", () => hit.closeTooltip())
        el.addEventListener("keydown", (event) => {
          const key = (event as KeyboardEvent).key
          if (key === "Enter" || key === " ") {
            event.preventDefault()
            open()
            return
          }
          const direction = ARROWS[key]
          if (!direction) return
          event.preventDefault()
          const next = nextDot(keyed, s.site, direction)
          if (next) keyed.find((k) => k.site === next)?.el.focus()
        })
      }
      // The one dot in the Tab order; starts on the focused dot (see below)
      function setTabStop(site?: string) {
        const stop = keyed.find((k) => k.site === site) ?? keyed[0]
        for (const k of keyed)
          k.el.setAttribute("tabindex", k === stop ? "0" : "-1")
      }
      setTabStop()

      // The searched ZIP's dot: its county's (the one nearest the ZIP, if the county
      // has several monitors), with the ZIP as a label above it. With no reading for
      // that county, the label marks the ZIP itself.
      const home = pin
        ? sites
            .filter((s) => s.county_code === pin.countyCode)
            .sort(
              (a, b) =>
                distanceMiles(pin.lat, pin.lon, a.lat, a.lon) -
                distanceMiles(pin.lat, pin.lon, b.lat, b.lon),
            )[0]
        : undefined
      // Zero-size markers centered on their spot; the CSS draws around it
      const marker = (lat: number, lon: number, html: string) =>
        L.marker([lat, lon], {
          icon: L.divIcon({ className: "", html, iconSize: [0, 0] }),
          interactive: false,
          keyboard: false,
        }).addTo(map!)
      const label = pin
        ? marker(
            home?.lat ?? pin.lat,
            home?.lon ?? pin.lon,
            `<div class="home-marker"><span class="home-label">${escapeHtml(pin.label)}</span></div>`,
          )
        : undefined
      // Moved onto whichever dot has the focus (see below)
      const pulse = marker(
        0,
        0,
        `<div class="home-marker"><span class="home-pulse"></span></div>`,
      ).setOpacity(0)
      const restyle = () =>
        byName.forEach((dot, name) =>
          dot.setStyle(
            name === focusRef.current
              ? FOCUS_DOT
              : dotStyle(plain ? undefined : map!.getZoom()),
          ),
        )
      if (!plain) map.on("zoomend", restyle)
      // Keeps the label inside the map (and the screen): near an edge, as on a phone,
      // it slides along instead of being cut off. Measured unshifted each time.
      const container_ = container.current
      const fitLabel = () => {
        const text = label
          ?.getElement()
          ?.querySelector<HTMLElement>(".home-label")
        if (!text) return
        text.style.removeProperty("--label-shift")
        const box = container_.getBoundingClientRect()
        const rect = text.getBoundingClientRect()
        const shift = labelShift(
          { left: rect.left, right: rect.right },
          {
            left: Math.max(box.left, 0),
            right: Math.min(box.right, document.documentElement.clientWidth),
          },
        )
        if (shift) text.style.setProperty("--label-shift", `${shift}px`)
      }
      map.on("move zoom resize", fitLabel)
      setDots({
        byName,
        home: home?.site,
        zip: pin?.label,
        label,
        pulse,
        restyle,
        fitLabel,
        setTabStop,
      })
    }

    setup().catch((error) => {
      // e.g. /texas.json didn't load: say so instead of a blank box
      console.error("Map failed to load", error)
      if (!cancelled) setFailed(true)
    })
    return () => {
      cancelled = true
      map?.remove()
    }
  }, [sitesJson, pinJson, pathname, router, plain, preview])

  // The focus is the dot the side panel shows: the one picked on the map, else the
  // searched ZIP's. It's drawn largest, on top, with the pulsing ring and the label:
  // the ZIP on the ZIP's own dot, else the picked county's (or monitor's) name.
  useEffect(() => {
    if (!dots) return
    const { byName, home, zip, label, pulse, restyle, fitLabel, setTabStop } =
      dots
    const focus = selected && byName.has(selected) ? selected : home
    focusRef.current = focus
    restyle()
    setTabStop(focus)
    const focused = focus ? byName.get(focus) : undefined
    focused?.bringToFront()
    if (focused) pulse.setLatLng(focused.getLatLng()).setOpacity(1)
    else pulse.setOpacity(0)
    if (label && focus && focused) {
      label.setLatLng(focused.getLatLng())
      const text = label.getElement()?.querySelector(".home-label")
      if (text)
        text.textContent =
          focus === home && zip ? zip : splitMonitorName(focus).name
    }
    // With no dot to sit on (the ZIP's county has no reading), it sits lower
    label?.getElement()?.firstElementChild?.classList.toggle("small", !focused)
    fitLabel()
  }, [dots, selected])

  return (
    <div className="relative h-full w-full">
      {/* Past the map in one keypress (it's a single Tab stop, but Leaflet's own
          panning stop comes with it); shown only when it has keyboard focus */}
      {!plain && (
        <a
          href={`#${id}-after`}
          className="material sr-only rounded-full px-4 py-2 text-sm font-medium focus:not-sr-only focus:absolute focus:top-20 focus:left-4 focus:z-[1001] max-lg:focus:top-28"
        >
          Skip the map
        </a>
      )}
      <div
        ref={container}
        role="region"
        aria-label="Map of Texas air quality"
        aria-describedby={plain ? undefined : `${id}-keys`}
        aria-busy={opening}
        className="h-full w-full bg-sky"
        // Inline, to beat leaflet.css's gray container background
        style={plain ? { background: "transparent" } : undefined}
      />
      {!plain && (
        <>
          <p id={`${id}-keys`} hidden>
            Each county&apos;s monitor is a button. Use the arrow keys to move
            between them and Enter to open one.
          </p>
          <span id={`${id}-after`} tabIndex={-1} />
        </>
      )}
      {failed && (
        <p
          role="status"
          className="absolute inset-0 flex items-center justify-center p-6 text-center text-sm text-muted-foreground"
        >
          The map couldn&apos;t load. Reload the page to try again.
        </p>
      )}
      {opening && (
        <div
          role="status"
          className="material pointer-events-none absolute top-20 left-1/2 z-[1000] -translate-x-1/2 rounded-full px-4 py-2 text-sm font-medium max-lg:top-36"
        >
          Loading…
        </div>
      )}
    </div>
  )
}

/** Small key for the heatmap colors. */
export function HeatmapLegend({ date }: { date?: string }) {
  return (
    <div className="material pointer-events-auto rounded-2xl px-3 py-2 text-xs max-lg:px-2.5 max-lg:py-1.5 max-lg:text-[11px]">
      {/* "Latest": the dots are the day's readings, not the panel's forecast */}
      <div className="mb-1.5 font-medium">
        Latest AQI{date ? ` · ${date}` : ""}
      </div>
      {/* Segments are split by a see-through border, not a gap, so every split is the same
          width at any display scaling (see AqiScale) */}
      <div className="flex">
        {categories.map((c, i, shown) => (
          <div key={c.key} className="flex flex-col items-center gap-1">
            {/* Round only the two ends of the bar. (`first:` matched every segment,
                since each one is the first child of its own column.) */}
            <span
              className={cn(
                "h-2 bg-clip-padding",
                // 3px split, plus 32px of color like the first segment (all six
                // categories, Hazardous too, in a key that stays small on phones)
                // narrower on phones, where it sits over the map
                i === 0
                  ? "w-8 rounded-l max-lg:w-6"
                  : "w-[35px] border-l-3 border-transparent max-lg:w-[27px]",
                i === shown.length - 1 && "rounded-r",
              )}
              style={{ backgroundColor: `var(--aqi-${c.key})` }}
            />
            <span className="text-muted-foreground">{c.lo}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
