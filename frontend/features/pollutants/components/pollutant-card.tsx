import { ChangeChip } from "@/features/air-quality"
import type { PollutantPoint } from "@/lib/api"
import { aqiColor, getCategory } from "@/lib/aqi"
import { formatApiDate } from "@/lib/utils"
import { POLLUTANT_ABOUT } from "../pollutants"
import { PollutantTrend } from "./pollutant-trend"

type PollutantCardProps = {
  name: string
  /* daily AQI for this pollutant, oldest first */
  points: PollutantPoint[]
  /* its newest reading (the API's `latest`); defaults to the last point */
  latest?: PollutantPoint
  /* the days the sparkline spans, the same for every card */
  span?: { start: string; end: string }
  /* highest pollutant on the latest day, so it's the one setting the AQI */
  main?: boolean
}

/** One pollutant now: its AQI and category, its last 30 days, and the change since its previous reading. */
export function PollutantCard({
  name,
  points,
  latest = points[points.length - 1],
  span,
  main,
}: PollutantCardProps) {
  // The reading before the latest one, for the change
  const previous = points.findLast((p) => p.date < latest.date)
  const category = getCategory(latest.aqi)

  return (
    <div className="flex flex-col gap-2.5 border-t pt-5 pb-2">
      <div className="flex items-start justify-between gap-2">
        <div className="flex flex-col gap-0.5">
          <h3 className="text-base font-semibold">{name}</h3>
          <p className="text-sm text-muted-foreground">
            {POLLUTANT_ABOUT[name]}
          </p>
        </div>
        {main && (
          <span className="shrink-0 rounded-full bg-accent px-2.5 py-1 text-xs font-medium whitespace-nowrap text-aqi-good-ink">
            Main pollutant
          </span>
        )}
      </div>

      <p className="mt-1 flex items-baseline gap-1.5">
        <span className="text-4xl leading-none font-light tracking-tight tabular-nums">
          {latest.aqi}
        </span>
        <span className="text-sm text-muted-foreground">
          AQI on{" "}
          {formatApiDate(latest.date, { month: "short", day: "numeric" })}
        </span>
      </p>
      <p
        className="flex items-center gap-2 text-sm"
        style={{ color: aqiColor(category.key, "ink") }}
      >
        <span
          aria-hidden
          className="size-2 rounded-full"
          style={{ background: aqiColor(category.key) }}
        />
        {category.name}
      </p>

      {/* One day draws no line, so say why the space is empty */}
      {points.length > 1 ? (
        <PollutantTrend
          points={points}
          start={span?.start}
          end={span?.end}
          className="h-10"
        />
      ) : (
        <p className="flex h-10 items-center text-xs text-muted-foreground">
          The trend fills in day by day.
        </p>
      )}

      {previous && (
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-muted-foreground">
          <ChangeChip
            from={previous.aqi}
            to={latest.aqi}
            className="px-1.5 py-0.5 text-xs"
          />
          <span>
            since{" "}
            {formatApiDate(previous.date, { month: "short", day: "numeric" })}
          </span>
        </p>
      )}
    </div>
  )
}
