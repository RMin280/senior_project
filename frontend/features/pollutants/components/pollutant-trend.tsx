"use client"

import { Line, LineChart, Tooltip, YAxis } from "recharts"
import { ChartContainer, type ChartConfig } from "@/components/ui/chart"
import type { PollutantPoint } from "@/lib/api"
import { cn, formatApiDate } from "@/lib/utils"
import { dailySpots } from "../trend"

const chartConfig = {
  aqi: { label: "AQI", color: "var(--muted-foreground)" },
} satisfies ChartConfig

/** Small trend line of one pollutant's daily AQI, with the day under the pointer.
    Drawn day by day from `start` to `end` (by default its own first and last reading),
    so missing days are gaps; give every card the same window to line them up. */
export function PollutantTrend({
  points,
  start = points[0]?.date,
  end = points.at(-1)?.date,
  className,
}: {
  points: PollutantPoint[]
  start?: string
  end?: string
  className?: string
}) {
  const spots = start && end ? dailySpots(points, start, end) : []
  return (
    <ChartContainer
      config={chartConfig}
      className={cn("aspect-auto h-14 w-full", className)}
      aria-hidden
    >
      <LineChart
        // Not a keyboard stop: the card around it already gives the latest value
        // and the change; hovering shows each day
        accessibilityLayer={false}
        data={spots}
        margin={{ top: 4, right: 4, bottom: 4, left: 4 }}
      >
        <YAxis hide domain={[0, (max: number) => Math.max(60, max)]} />
        <Tooltip
          cursor={{ stroke: "var(--border)" }}
          content={({ active, payload }) =>
            active && payload?.length && payload[0].payload.aqi != null ? (
              <div className="rounded-lg border bg-card px-2 py-1 text-xs shadow-raised">
                {formatApiDate(payload[0].payload.date, {
                  month: "short",
                  day: "numeric",
                  year: "numeric",
                })}
                {" · "}
                <b>AQI {payload[0].payload.aqi}</b>
              </div>
            ) : null
          }
        />
        <Line
          dataKey="aqi"
          type="monotone"
          stroke="var(--color-aqi)"
          strokeWidth={1.5}
          dot={false}
          activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--card)" }}
          isAnimationActive={false}
        />
      </LineChart>
    </ChartContainer>
  )
}
