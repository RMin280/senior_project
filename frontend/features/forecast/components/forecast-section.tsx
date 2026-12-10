import { Section } from "@/components/layout/section"
import type { Forecast, HistoryPoint } from "@/lib/api"
import { formatApiDate } from "@/lib/utils"
import { forecastTitle } from "../timeline"
import { ForecastDay } from "./forecast-day"
import { TimelineChart } from "./timeline-chart"

type ForecastSectionProps = {
  /* forecast days, tomorrow first */
  days: Forecast[]
  history: HistoryPoint[]
}

export function ForecastSection({ days, history }: ForecastSectionProps) {
  return (
    <Section
      wide
      id="forecast"
      title={forecastTitle(days.length)}
      description={
        days.length > 0
          ? "Solid is measured, dashed is our forecast, and the shading around it is the likely range. Gaps are days without a reading."
          : "Measured AQI. Gaps are days without a reading."
      }
    >
      {/* One day is already the chart's readout (and the card above), so the list is only
          for several */}
      {days.length > 1 ? (
        <div className="mt-6 grid gap-x-10 sm:grid-cols-3">
          {days.map((day) => (
            <ForecastDay
              key={day.forecast_date}
              day={formatApiDate(day.forecast_date, { weekday: "long" })}
              date={formatApiDate(day.forecast_date, {
                month: "short",
                day: "numeric",
              })}
              aqi={day.predicted_aqi}
              error={Math.round(day.expected_error)}
            />
          ))}
        </div>
      ) : (
        days.length === 0 && (
          <p className="mt-6 text-muted-foreground">
            No forecast for this area right now.
          </p>
        )
      )}
      {/* 5Y is the longest range, so don't send the chart more than that */}
      <TimelineChart history={history.slice(-1830)} forecastDays={days} />
    </Section>
  )
}
