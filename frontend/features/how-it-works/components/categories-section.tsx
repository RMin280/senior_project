import { Section } from "@/components/layout/section"
import { aqiColor, categories } from "@/lib/aqi"

/** The six AQI categories behind every color on the map and dashboard: the scale
    itself first, then each category in its own colors with what it means. */
export function CategoriesSection() {
  return (
    <Section
      id="colors"
      title="What the colors mean"
      description="Sylph uses the EPA's Air Quality Index (AQI). The higher the number, the more polluted the air."
    >
      {/* The scale the app's chips and bars are cut from; each band starts at its number */}
      <div aria-hidden className="mt-10">
        <div className="grid grid-cols-6 gap-1">
          {categories.map((c) => (
            <span
              key={c.key}
              className="h-3 first:rounded-l-full last:rounded-r-full"
              style={{ backgroundColor: aqiColor(c.key) }}
            />
          ))}
        </div>
        <div className="mt-2 grid grid-cols-6 gap-1 text-xs text-muted-foreground tabular-nums">
          {categories.map((c) => (
            <span key={c.key}>{c.lo}</span>
          ))}
        </div>
      </div>

      <ul className="mt-10 grid gap-x-10 gap-y-7 sm:grid-cols-2">
        {categories.map((c) => (
          <li key={c.key}>
            <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span
                className="rounded-full px-3 py-1 text-sm font-semibold"
                style={{
                  backgroundColor: aqiColor(c.key, "tint"),
                  color: aqiColor(c.key, "ink"),
                }}
              >
                {c.name}
              </span>
              <span className="text-sm text-muted-foreground tabular-nums">
                {c.lo} to {c.hi}
              </span>
            </p>
            <p className="mt-2 max-w-[42ch] text-[15px] leading-relaxed text-muted-foreground">
              {c.description}
            </p>
          </li>
        ))}
      </ul>
    </Section>
  )
}
