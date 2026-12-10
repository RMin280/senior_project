import type { Metadata } from "next"
import { notFound } from "next/navigation"
import { Navbar } from "@/components/layout/navbar"
import {
  AqiHeatmap,
  ForecastPanel,
  HeatmapLegend,
  MapSearch,
} from "@/features/map"
import { NearbyList, nearestCounties, withPrevious } from "@/features/nearby"
import {
  getCounties,
  getCounty,
  getForecast,
  getMapPoints,
  getZip,
  type MonitorReading,
  type ZipResult,
} from "@/lib/api"
import { formatApiDate, splitMonitorName } from "@/lib/utils"

/* "Map · 77002, Harris County". getZip is cached, so the page reuses this call. */
export async function generateMetadata({
  params,
}: PageProps<"/map/[zip]">): Promise<Metadata> {
  const { zip } = await params
  const result = await getZip(zip).catch(() => null)
  return {
    title: result
      ? `Map · ${zip}, ${result.home_county_name} County`
      : "ZIP code not found",
  }
}

/* Map view: Texas AQI heatmap with a forecast panel on the left, for the
   searched ZIP or for a monitor picked on the map (?site=<monitor name>). */
export default async function MapPage({
  params,
  searchParams,
}: PageProps<"/map/[zip]">) {
  const { zip } = await params
  const { site } = await searchParams
  const [result, points, counties] = await Promise.all([
    getZip(zip),
    // Optional: without them the panel still shows the ZIP's forecast, the map just
    // has no dots and Nearby is empty
    getMapPoints().catch(() => null),
    getCounties().catch(() => []),
  ])
  if (!result) notFound()
  const monitor = points?.sites.find((s) => s.site === site)
  const monitorView = monitor ? await monitorPanel(monitor, zip) : null
  // The closest other monitored counties to the picked monitor, or to the ZIP
  const from =
    monitor && monitorView
      ? { lat: monitor.lat, lon: monitor.lon, countyCode: monitor.county_code }
      : {
          lat: result.zip_lat,
          lon: result.zip_lon,
          countyCode: result.county.county_code,
        }
  // Independent, so fetched side by side
  const [panel, nearby] = await Promise.all([
    monitorView ?? zipPanel(result),
    withPrevious(nearestCounties(counties, from, 3)),
  ])
  const pin = {
    lat: result.zip_lat,
    lon: result.zip_lon,
    label: zip,
    countyCode: result.county.county_code,
  }

  return (
    <div className="flex h-dvh flex-col">
      {/* The map comes last in the page so the keyboard reaches the search and the panel
          before its many dots; on phones `order-first` still shows it on top */}
      <main className="relative flex-1 overflow-hidden max-lg:flex max-lg:flex-col max-lg:overflow-y-auto">
        {/* Overlays: the nav and search floating on the map's top edge (no bar above it),
            the legend at the bottom. The nav is centered on the page: stacked over the search
            on phones; in a 3-column grid (empty, nav, search) on wide screens. In between
            (lg) the page is too narrow to center it clear of the panel, so it sits beside it. */}
        <div className="pointer-events-none absolute top-4 right-4 left-4 z-[1000] flex flex-col items-center gap-2 lg:left-[432px] lg:flex-row lg:items-start lg:justify-between xl:left-4 xl:grid xl:grid-cols-[1fr_auto_1fr]">
          <Navbar className="pointer-events-auto p-0 xl:col-start-2" />
          <div className="flex w-full justify-center lg:w-auto lg:flex-1 lg:justify-end xl:col-start-3">
            <MapSearch />
          </div>
        </div>
        {/* On phones the legend sits just under the map (between it and the panel) so it
            doesn't cover the map's lower-left */}
        <div className="pointer-events-none absolute right-4 bottom-8 z-[1000] max-lg:static max-lg:-order-1 max-lg:px-4 max-lg:pt-3">
          <HeatmapLegend
            date={
              points
                ? formatApiDate(points.date, { month: "short", day: "numeric" })
                : undefined
            }
          />
        </div>

        <div className="z-[1000] p-4 max-lg:shrink-0 lg:absolute lg:top-4 lg:bottom-4 lg:left-4 lg:w-[400px] lg:overflow-x-hidden lg:overflow-y-auto lg:p-0">
          <ForecastPanel {...panel}>
            <NearbyList
              places={nearby.map((place) => {
                // Opens the county like clicking its dot on the map
                const dot = points?.sites.find(
                  (s) => s.county_code === place.county.county_code,
                )
                return {
                  ...place,
                  href: dot
                    ? `/map/${zip}?site=${encodeURIComponent(dot.site)}`
                    : undefined,
                }
              })}
            />
          </ForecastPanel>
        </div>

        <div className="absolute inset-0 max-lg:relative max-lg:order-first max-lg:h-[55vh] max-lg:shrink-0">
          <AqiHeatmap
            sites={points?.sites ?? []}
            pin={pin}
            selected={monitorView ? monitor?.site : undefined}
          />
        </div>
      </main>
    </div>
  )
}

/* Side panel for the searched ZIP */
function zipPanel(result: ZipResult) {
  const { zip, county } = result
  return {
    title: zip,
    place: result.uses_nearest_county
      ? `${result.home_county_name} County · using ${county.county_name} County monitors`
      : `${county.county_name} County`,
    county,
    forecast: result.forecast,
    link: { href: `/zipcodes/${zip}`, label: "Open full dashboard" },
  }
}

/* Side panel for a monitor picked on the map: its county's forecast.
   null if the API doesn't know that county yet, so the ZIP's panel shows instead. */
async function monitorPanel(monitor: MonitorReading, zip: string) {
  const code = monitor.county_code
  const [county, forecast] = await Promise.all([
    getCounty(code),
    getForecast(code),
  ])
  if (!county) return null
  // The site codes show smaller, after the name
  const { name, codes } = splitMonitorName(monitor.site)
  const place = `${county.county_name} County`
  return {
    title: name,
    titleNote: codes,
    // A county's own reading is already titled with the county
    place: name === place ? undefined : place,
    county,
    forecast,
    // The dashboard shows the same monitor, and its "Back to map" returns here
    link: {
      href: `/zipcodes/${zip}?site=${encodeURIComponent(monitor.site)}`,
      label: "Open full dashboard",
    },
    back: { href: `/map/${zip}`, to: zip },
  }
}
