import { Section } from "@/components/layout/section"
import type { PollutantHistory } from "@/lib/api"
import { formatApiDate } from "@/lib/utils"
import { POLLUTANT_ORDER } from "../pollutants"
import { trendWindow } from "../trend"
import { PollutantCard } from "./pollutant-card"

/** Each pollutant's AQI on the latest day: estimated from Google's hourly readings
    for every county, with the county's EPA monitors (AirNow) for the days before
    those. `latestDate` is the day of the page's headline reading: when the newest
    pollutant data lags it (monitors only), none is marked "main". */
export function PollutantsSection({
  data,
  latestDate,
}: {
  data: PollutantHistory | null
  latestDate: string
}) {
  const names = POLLUTANT_ORDER.filter((n) => data?.pollutants[n]?.length)
  const latest = names.map((n) => data!.latest[n])
  const newest = latest.reduce((a, p) => (p.date > a ? p.date : a), "")
  // The day's AQI is its highest pollutant, so that one "sets" it
  const top = Math.max(
    ...latest.filter((p) => p.date === newest).map((p) => p.aqi),
  )
  const current = newest >= latestDate
  // Every sparkline spans the same days, so a short series shows as short
  const span = trendWindow(names.map((n) => data!.pollutants[n])) ?? undefined
  const estimated = data?.estimated_from
  // Any days from the monitors, before Google's estimates start
  const measured =
    estimated && names.some((n) => data!.pollutants[n][0].date < estimated)

  return (
    <Section
      wide
      id="pollutants"
      title="In the air"
      description="Each pollutant on the latest day, with its last 30 days. The main pollutant sets the overall AQI."
    >
      {names.length === 0 ? (
        <p className="mt-6 text-muted-foreground">
          No per-pollutant readings for this county yet.
        </p>
      ) : (
        <>
          <div className="mt-6 grid gap-x-10 gap-y-2 sm:grid-cols-2 lg:grid-cols-3">
            {names.map((name, i) => (
              <PollutantCard
                key={name}
                name={name}
                points={data!.pollutants[name]}
                latest={latest[i]}
                span={span}
                main={
                  // Google names it; for monitor days, the one with the top reading
                  data!.main
                    ? name === data!.main
                    : current &&
                      latest[i].date === newest &&
                      latest[i].aqi === top
                }
              />
            ))}
          </div>
          <p className="mt-6 text-xs text-muted-foreground">
            {estimated
              ? `Estimated from Google's hourly readings for the county, worked out per day the way the EPA does.${measured ? ` Days before ${formatApiDate(estimated, { month: "short", day: "numeric" })} are the highest reading from the county's EPA monitors.` : ""}`
              : current
                ? `Highest reading in the county each day, as of ${formatApiDate(newest)}. Source: AirNow.`
                : `The county's AirNow monitors last reported on ${formatApiDate(newest)}, so these can differ from the latest reading above.`}
          </p>
        </>
      )}
    </Section>
  )
}
