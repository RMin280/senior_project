import {
  ArrowRightIcon,
  BroadcastIcon,
  ChartLineUpIcon,
  CloudSunIcon,
} from "@phosphor-icons/react/ssr"
import { Section } from "@/components/layout/section"

const steps = [
  {
    Icon: BroadcastIcon,
    title: "We read the air",
    text: "Google's Air Quality API gives an hourly reading for every Texas county. For the past, government monitors' daily readings of ozone and fine and coarse particles (PM2.5 and PM10) go back to 2015.",
  },
  {
    Icon: CloudSunIcon,
    title: "We add the weather",
    text: "Heat, wind, humidity and rain change how pollution builds up and clears out, so each county also gets the day's measured weather and tomorrow's weather forecast from Open-Meteo.",
  },
  {
    Icon: ChartLineUpIcon,
    title: "A model forecasts tomorrow",
    text: "A LightGBM model looks at the past week of readings, the time of year, the pollutant driving today's AQI and tomorrow's weather, then predicts tomorrow's AQI. The version we tested learned from 2015 to 2022 (tuned on 2023), so every test day below was new to it; the one making forecasts now was retrained on every day through November 2026.",
  },
]

/** The three steps from air readings to a forecast, drawn as one flow: each step's icon
    sits on a line that runs on to the next (across on wide screens, down on phones). */
export function HowSteps() {
  return (
    <Section
      id="steps"
      title="From readings to a forecast"
      description="The same three steps, for every Texas county."
    >
      <ol className="mt-10 grid gap-10 sm:grid-cols-3 sm:gap-8">
        {steps.map(({ Icon, title, text }, i) => (
          <li key={title} className="relative pl-16 sm:pl-0">
            {i < steps.length - 1 && (
              <>
                {/* To the next step: down on phones... */}
                <span
                  aria-hidden
                  className="absolute top-14 -bottom-8 left-6 w-px bg-primary/25 sm:hidden"
                />
                {/* ...across on wide screens, ending in an arrow at the next icon */}
                <span
                  aria-hidden
                  className="absolute top-6 -right-6 left-16 hidden h-px bg-primary/25 sm:block"
                />
                <ArrowRightIcon
                  size={14}
                  weight="bold"
                  aria-hidden
                  className="absolute top-[17px] -right-7 hidden text-primary/60 sm:block"
                />
              </>
            )}
            <span className="absolute top-0 left-0 flex size-12 items-center justify-center rounded-full bg-accent text-primary sm:static">
              <Icon size={22} aria-hidden />
            </span>
            <h3 className="pt-2.5 text-xl leading-snug font-medium sm:mt-5 sm:pt-0">
              {title}
            </h3>
            <p className="mt-2 max-w-[38ch] text-[15px] leading-relaxed text-muted-foreground">
              {text}
            </p>
          </li>
        ))}
      </ol>
    </Section>
  )
}
