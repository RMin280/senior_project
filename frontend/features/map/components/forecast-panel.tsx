import type { ReactNode } from "react"
import Link from "next/link"
import { ArrowLeftIcon, ArrowRightIcon } from "@phosphor-icons/react/ssr"
import { AqiChip, AqiScale } from "@/features/air-quality"
import type { County, Forecast } from "@/lib/api"
import { getCategory } from "@/lib/aqi"
import { cn, formatApiDate } from "@/lib/utils"

type ForecastPanelProps = {
  /* the searched ZIP code, or the name of a monitor picked on the map */
  title: string
  /* smaller text after the title, e.g. a monitor's site codes */
  titleNote?: string
  /* line under the title, e.g. the county; left out when the title already says it */
  place?: string
  county: County
  forecast: Forecast | null
  /* main button at the bottom, filling the row */
  link: { href: string; label: string }
  /* shorter button to its left, back to the searched ZIP */
  back?: { href: string; to: string }
  /* more sections after the forecast, e.g. the nearby list */
  children?: ReactNode
}

/** Left-side card on the map: a place's forecast and its nearby counties. On wide screens
    it fills the left side top to bottom, its buttons at the foot. */
export function ForecastPanel({
  title,
  titleNote,
  place,
  county,
  forecast,
  link,
  back,
  children,
}: ForecastPanelProps) {
  const aqi = forecast?.predicted_aqi ?? county.latest_aqi
  const category = getCategory(aqi)
  const latestCategory = getCategory(county.latest_aqi)
  const latestDay = formatApiDate(county.latest_date, {
    month: "short",
    day: "numeric",
  })
  // Monitor names are much longer than a ZIP code, so they get a smaller title
  const isZip = /^\d{5}$/.test(title)

  return (
    <div className="material flex flex-col gap-5 rounded-3xl p-6 lg:min-h-full">
      <header>
        {/* leading-none here too, so a note that wraps gets a short line of its own */}
        <h1 className="leading-none">
          <span
            className={cn(
              "font-display leading-none font-light tracking-tighter",
              isZip ? "text-5xl tabular-nums" : "text-3xl",
            )}
          >
            {title}
          </span>
          {titleNote && (
            <>
              {" "}
              <span className="text-sm leading-none whitespace-nowrap text-muted-foreground">
                {titleNote}
              </span>
            </>
          )}
        </h1>
        {place && <p className="mt-2 text-sm text-muted-foreground">{place}</p>}
      </header>

      {/* Spaced in two groups (the forecast with what it means, then the scale with its
          details) instead of an even 12px between everything; same total height */}
      <section aria-labelledby="our-forecast" className="flex flex-col">
        <div className="flex items-baseline justify-between border-b pb-2">
          {/* Says which day the big number is: the forecast, not today's reading the
              map's dots show (they can be in different categories) */}
          <h2 id="our-forecast" className="font-display text-lg font-semibold">
            {forecast ? "Forecast" : "Latest reading"}
          </h2>
          <span className="text-xs text-muted-foreground">
            {forecast
              ? `for ${formatApiDate(forecast.forecast_date, {
                  weekday: "short",
                  month: "short",
                  day: "numeric",
                })}`
              : latestDay}
          </span>
        </div>
        {/* The chip sits beside the number on its baseline, and wraps under it when the name is long */}
        <div className="mt-4 flex flex-wrap items-baseline justify-between gap-3">
          <div className="flex items-start gap-2.5">
            {/* 128px, the same size as the dashboard's reading card */}
            <span className="font-display text-9xl leading-none font-light tracking-tighter tabular-nums">
              {aqi}
            </span>
            <span className="mt-5 text-sm leading-tight font-medium text-muted-foreground">
              US
              <br />
              AQI
            </span>
          </div>
          <AqiChip aqi={aqi} />
        </div>
        <p className="mt-2 font-display text-base leading-snug">
          {category.description}
        </p>
        {/* Full width, so it lines up with the section dividers */}
        <AqiScale aqi={aqi} className="mt-4 max-w-none" />
        <p className="mt-2 text-xs text-muted-foreground">
          {forecast
            ? `Usually within ±${Math.round(forecast.expected_error)} AQI. The map's dots show the latest readings: here ${county.latest_aqi}, ${latestCategory.name}, on ${latestDay}.`
            : `No forecast for this county. This is its latest reading, the same one its dot on the map shows.`}
        </p>
      </section>

      {children}

      <div className="flex gap-2 lg:mt-auto">
        {back && (
          // Inset ring instead of a border, so both buttons stay the same height
          <Link
            href={back.href}
            aria-label={`Back to ${back.to}`}
            className="flex items-center justify-center gap-2 rounded-full bg-background px-4 py-3 text-sm font-semibold ring-1 ring-border ring-inset hover:bg-muted"
          >
            <ArrowLeftIcon size={16} weight="bold" aria-hidden />
            {back.to}
          </Link>
        )}
        <Link
          href={link.href}
          className="flex flex-1 items-center justify-center gap-2 rounded-full bg-primary px-5 py-3 text-sm font-semibold text-primary-foreground hover:bg-primary/85"
        >
          {link.label}
          <ArrowRightIcon size={16} weight="bold" aria-hidden />
        </Link>
      </div>
    </div>
  )
}
