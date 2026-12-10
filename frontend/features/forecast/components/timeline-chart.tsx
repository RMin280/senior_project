"use client"

import { useState } from "react"
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceDot,
  ReferenceLine,
  usePlotArea,
  XAxis,
  YAxis,
} from "recharts"
import {
  ChartContainer,
  ChartTooltip,
  type ChartConfig,
} from "@/components/ui/chart"
import { Slider } from "@/components/ui/slider"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { AqiChip } from "@/features/air-quality"
import type { Forecast, HistoryPoint } from "@/lib/api"
import { aqiColor, categories } from "@/lib/aqi"
import { formatApiDate } from "@/lib/utils"
import {
  chartPoints,
  isLoneReading,
  NO_READING,
  ranges,
  type Range,
} from "../timeline"

type TimelineChartProps = {
  history: HistoryPoint[]
  /* forecast days after the latest reading, drawn dashed with their likely ranges */
  forecastDays: Forecast[]
}

// Ink lines, like the design (color stays for the AQI categories)
const chartConfig = {
  aqi: { label: "Measured", color: "var(--foreground)" },
  forecast: { label: "Forecast", color: "var(--foreground)" },
  range: { label: "Likely range", color: "var(--foreground)" },
} satisfies ChartConfig

const WEEK_MS = 7 * 24 * 60 * 60 * 1000

const shortDate = (date: string) =>
  formatApiDate(date, { month: "short", day: "numeric" })

/* Category name inside the top of its band, in the category's ink */
function BandLabel({
  viewBox,
  name,
  color,
}: {
  viewBox?: unknown
  name: string
  color: string
}) {
  const { x = 0, y = 0 } = (viewBox ?? {}) as { x?: number; y?: number }
  return (
    <text
      x={x + 10}
      y={y + 18}
      fontSize={12}
      fontWeight={500}
      fill={color}
      pointerEvents="none"
    >
      {name}
    </text>
  )
}

/* "Measured | Forecast" on either side of the split. With a single forecast day there's
   no room for "Forecast" past the split, so only "Measured" shows (the dashed line and
   the section's description still say which part is the forecast). */
function SplitLabel({ viewBox }: { viewBox?: unknown }) {
  const { x = 0, y = 0 } = (viewBox ?? {}) as { x?: number; y?: number }
  const plot = usePlotArea()
  const room = plot ? plot.x + plot.width - x : 0
  // With a single measured day the split sits at the left edge: no room for "Measured",
  // and "Forecast" would cover the band name there
  if (!plot || x - plot.x < 72) return null
  return (
    <g fontSize={12} fill="var(--muted-foreground)" pointerEvents="none">
      <text x={x - 8} y={y + 14} textAnchor="end">
        Measured
      </text>
      {room >= 64 && (
        <text x={x + 8} y={y + 14}>
          Forecast
        </text>
      )}
    </g>
  )
}

/* An x-axis date. The forecast's tick sits at the right edge; the latest reading's
   steps aside when it would run into it (the long ranges squeeze them together). */
function DateTick({
  x,
  y,
  payload,
  latestDate,
  forecastDate,
  firstLabel,
}: {
  x: number | string
  y: number | string
  payload: { value: string }
  latestDate: string
  forecastDate?: string
  firstLabel: string
}) {
  const plot = usePlotArea()
  const date = payload.value
  const isLatest = date === latestDate
  const isForecast = date === forecastDate
  if (isLatest && forecastDate && plot && plot.x + plot.width - Number(x) < 80)
    return null
  return (
    <text
      x={x}
      y={y}
      dy={12}
      fontSize={12}
      textAnchor={isForecast ? "end" : isLatest ? "middle" : "start"}
      fill={isLatest ? "var(--foreground)" : "var(--muted-foreground)"}
      fontWeight={isLatest ? 600 : 400}
    >
      {isLatest || isForecast ? shortDate(date) : firstLabel}
    </text>
  )
}

//////////////////////////////////////////////////////////////////////////

export function TimelineChart({ history, forecastDays }: TimelineChartProps) {
  const [range, setRange] = useState<Range>("1M")
  const [active, setActive] = useState<number | null>(null) //index of the hovered spot

  // error handling
  if (history.length === 0) {
    return (
      <p className="mt-10 text-muted-foreground">
        No history for this area yet.
      </p>
    )
  }

  const points = chartPoints(history, range, forecastDays)
  const hasForecast = forecastDays.length > 0
  const lastIndex = points.length - 1
  const latestDate = history[history.length - 1].date
  const firstDate = points[0].date
  const forecastDate = forecastDays.at(-1)?.forecast_date
  // Most counties' history starts with the Google readings, so it can be a single day:
  // then every range shows the same thing, and the two end ticks would be one date
  const ranged = Date.parse(latestDate) - Date.parse(history[0].date) >= WEEK_MS

  // Active spot: the hovered one, else the forecast (or the latest reading)
  const index = Math.min(active ?? lastIndex, lastIndex)
  const point = points[index]
  // undefined on a day (week, month) without a reading
  const value = point.aqi ?? point.forecast
  const isForecast = point.aqi === undefined && point.forecast !== undefined

  // Room for the top of the forecast range, in whole category bands
  const top = Math.max(...points.map((p) => p.range?.[1] ?? p.aqi ?? 0))
  const yMax = Math.max(100, Math.ceil(top / 50) * 50)
  const yTicks = Array.from({ length: yMax / 50 + 1 }, (_, i) => i * 50).filter(
    (t) => yMax <= 200 || t % 100 === 0,
  )
  const bands = categories.filter((c) => c.lo < yMax)

  return (
    <div className="mt-10 flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        {/* Active Spot Readout. Not a live region: it changes on every mouse move, and
            the slider below already announces each spot to screen readers. */}
        <div className="flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-3">
            <p className="text-5xl leading-none font-light tracking-tight tabular-nums">
              {value === undefined ? "–" : isForecast ? `~${value}` : value}
            </p>
            {value !== undefined && <AqiChip aqi={value} />}
          </div>
          <p className="text-sm text-foreground/75">
            {point.label}, {point.kind}
          </p>
        </div>

        {/* Time Range Pills */}
        {ranged && (
          <ToggleGroup
            aria-label="Time range"
            value={[range]}
            onValueChange={(next) => {
              if (next[0]) {
                setRange(next[0] as Range)
                setActive(null)
              }
            }}
            className="max-w-full overflow-x-auto rounded-full bg-muted p-1"
          >
            {Object.keys(ranges).map((r) => (
              <ToggleGroupItem
                key={r}
                value={r}
                className="h-9 min-w-13 rounded-full px-4 text-sm aria-pressed:bg-background aria-pressed:font-semibold aria-pressed:shadow-sm"
              >
                {r}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        )}
      </div>

      {/* Trend Chart */}
      <ChartContainer config={chartConfig} className="aspect-auto h-72 w-full">
        <ComposedChart
          accessibilityLayer
          data={points}
          margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
          onMouseMove={(state) => {
            if (state.activeTooltipIndex != null) {
              setActive(Number(state.activeTooltipIndex))
            }
          }}
          onMouseLeave={() => setActive(null)}
        >
          {/* Grid and Axes: lines at the category edges */}
          <CartesianGrid vertical={false} />
          <XAxis
            dataKey="date"
            ticks={[
              ...new Set(
                [firstDate, latestDate, forecastDate].filter(
                  (d): d is string => d !== undefined,
                ),
              ),
            ]}
            tickLine={false}
            axisLine={false}
            tickMargin={10}
            interval={0}
            tick={(props: {
              x: number | string
              y: number | string
              payload: { value: string }
            }) => (
              <DateTick
                {...props}
                latestDate={latestDate}
                forecastDate={forecastDate}
                firstLabel={points[0].label.replace(/^Week of /, "")}
              />
            )}
          />
          <YAxis
            width={32}
            tickLine={false}
            axisLine={false}
            domain={[0, yMax]}
            ticks={yTicks}
          />

          {/* Hover Tracking (no popup; the readout shows the spot) */}
          <ChartTooltip cursor={false} content={() => null} />

          {/* Each category's band in its tint, so the line reads against Good, Moderate...
              at a glance; then the names inside the bands */}
          {bands.map((c, i) => (
            <ReferenceArea
              key={`band-${c.key}`}
              y1={i === 0 ? 0 : bands[i - 1].hi}
              y2={Math.min(c.hi, yMax)}
              fill={aqiColor(c.key, "tint")}
              fillOpacity={1}
              stroke="none"
              ifOverflow="hidden"
            />
          ))}
          {bands.map((c) => (
            <ReferenceLine
              key={c.key}
              y={Math.min(c.hi, yMax)}
              stroke="none"
              label={
                <BandLabel
                  name={c.key === "sensitive" ? "Sensitive groups" : c.name}
                  color={aqiColor(c.key, "ink")}
                />
              }
            />
          ))}

          {/* Where measured ends and the forecast begins */}
          {hasForecast && (
            <ReferenceLine
              x={latestDate}
              stroke="var(--foreground)"
              strokeOpacity={0.35}
              strokeDasharray="3 4"
              label={<SplitLabel />}
            />
          )}

          {/* Forecast range band, then the lines on top */}
          <Area
            dataKey="range"
            type="linear"
            stroke="none"
            fill="var(--color-range)"
            fillOpacity={0.08}
            connectNulls
            activeDot={false}
            isAnimationActive={false}
          />
          <Line
            dataKey="aqi"
            type="linear"
            stroke="var(--color-aqi)"
            strokeWidth={2}
            strokeLinejoin="round"
            // Missing days are gaps in the line; a reading alone between two gaps
            // has no line to draw, so it gets a dot
            dot={(props: { cx?: number; cy?: number; index?: number }) =>
              props.index !== undefined &&
              isLoneReading(points, props.index) ? (
                <circle
                  key={props.index}
                  cx={props.cx}
                  cy={props.cy}
                  r={2.5}
                  fill="var(--color-aqi)"
                />
              ) : (
                <g key={props.index} />
              )
            }
            activeDot={false}
            isAnimationActive={false}
          />
          <Line
            dataKey="forecast"
            type="linear"
            stroke="var(--color-forecast)"
            strokeWidth={2}
            strokeDasharray="6 5"
            connectNulls
            dot={false}
            activeDot={false}
            isAnimationActive={false}
          />

          {/* Active Spot Crosshair and Dot (hollow on the forecast) */}
          <ReferenceLine
            x={point.date}
            stroke="var(--foreground)"
            strokeOpacity={0.3}
          />
          {value !== undefined && (
            <ReferenceDot
              x={point.date}
              y={value}
              r={6}
              fill={isForecast ? "var(--card)" : "var(--foreground)"}
              stroke={isForecast ? "var(--foreground)" : "var(--card)"}
              strokeWidth={3}
            />
          )}
        </ComposedChart>
      </ChartContainer>

      {/* Trend Line Slider */}
      <Slider
        getAriaLabel={() => "Move through days"}
        getAriaValueText={(_, i) => {
          const p = points[i]
          if (p.kind === NO_READING) return `${p.label}: no reading`
          return `${p.label}: AQI ${p.aqi ?? `about ${p.forecast}`}, ${p.kind}`
        }}
        min={0}
        max={lastIndex}
        value={[index]}
        onValueChange={(next) =>
          setActive(Array.isArray(next) ? next[0] : next)
        }
      />
    </div>
  )
}
