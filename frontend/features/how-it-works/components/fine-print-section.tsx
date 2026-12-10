import { Section } from "@/components/layout/section"

const notes = [
  {
    title: "Every county has a current reading.",
    text: "Current readings come from Google's Air Quality API, which estimates the air for every county, including the many without a monitor.",
  },
  {
    title: "Today's number can still change.",
    text: "Google's readings are hourly. A day's AQI is worked out from its hours the way the EPA does (24-hour average for particles, worst 8 hours for ozone), so today's can move until the day is over.",
  },
  {
    title: "Google's readings are estimates.",
    text: "Google models the air rather than measuring it. Against EPA monitors in November 2026, its daily AQI landed in the same category 82% of the time and ran about 6 points high.",
  },
  {
    title: "Past days use the worst monitor reading.",
    text: "Before Google's readings, a county's AQI is the highest reading from any of its monitors, for whichever pollutant was worst that day, like the EPA's.",
  },
  {
    title: "Monitors measure different things.",
    text: "Google estimates six pollutants (PM2.5, PM10, ozone, NO2, CO and SO2) for every county. Before its readings, a county only has what its monitors measured, and many measure just ozone or particles, so older days can show fewer pollutants.",
  },
  {
    title: "Colors between dots are blended.",
    text: "The map blends the nearest counties' readings and fades out where none are close. The dots are the readings themselves.",
  },
]

const LINK = "text-primary underline underline-offset-4"

/** Limits worth knowing, and where the data comes from. */
export function FinePrintSection() {
  return (
    <Section id="fine-print" title="Good to know">
      <dl className="mt-8 grid gap-x-10 gap-y-6 sm:grid-cols-2">
        {notes.map((note) => (
          <div key={note.title}>
            <dt className="font-medium">{note.title}</dt>
            <dd className="mt-1 text-sm text-muted-foreground">{note.text}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-10 text-sm text-muted-foreground">
        Data from{" "}
        <a
          href="https://developers.google.com/maps/documentation/air-quality"
          className={LINK}
        >
          Google&apos;s Air Quality API
        </a>{" "}
        (current readings),{" "}
        <a
          href="https://aqs.epa.gov/aqsweb/airdata/download_files.html"
          className={LINK}
        >
          EPA AirData
        </a>{" "}
        (2015 to March 2026),{" "}
        <a href="https://www.airnow.gov/" className={LINK}>
          AirNow
        </a>{" "}
        (2021 on) and{" "}
        <a href="https://open-meteo.com/" className={LINK}>
          Open-Meteo
        </a>{" "}
        (weather).
      </p>
    </Section>
  )
}
