import { Section } from "@/components/layout/section"
import { Skeleton } from "@/components/ui/skeleton"
import {
  getModelComparison,
  getModelInfo,
  type ModelComparison,
  type ModelInfo,
} from "@/lib/api"
import { cn, formatApiDate } from "@/lib/utils"

const TITLE = "How accurate is it?"
const DESCRIPTION =
  "We test the model on days it never saw while it was being trained, and compare its forecasts with what the monitors measured."

// Full dates: the two evaluations below end two weeks apart, in the same month
const day = (date: string) =>
  formatApiDate(date, { month: "short", day: "numeric", year: "numeric" })
const percent = (share: number) => `${Math.round(share * 100)}%`

/** How often the forecast is right, from the backend's test results. */
export async function AccuracySection() {
  // The page still explains itself if the API is down; only the numbers go missing
  const [model, comparison] = await Promise.all([
    getModelInfo().catch(() => null),
    getModelComparison().catch(() => null),
  ])

  return (
    <Section id="accuracy" title={TITLE} description={DESCRIPTION}>
      {model ? (
        <Headline model={model} />
      ) : (
        <p className="mt-6 text-muted-foreground">
          Accuracy numbers aren&apos;t available right now.
        </p>
      )}
      {comparison && (
        <Comparison comparison={comparison} current={model?.model} />
      )}
    </Section>
  )
}

/** Shown while the numbers load. */
export function AccuracySkeleton() {
  return (
    <Section id="accuracy" title={TITLE} description={DESCRIPTION}>
      <div className="mt-10 flex max-w-3xl flex-col gap-3">
        <Skeleton className="h-8 w-full rounded-lg" />
        <Skeleton className="h-8 w-11/12 rounded-lg" />
        <Skeleton className="h-8 w-2/3 rounded-lg" />
      </div>
      <Skeleton className="mt-16 h-80 rounded-2xl" />
    </Section>
  )
}

/* The three headline numbers, said as one sentence: each number in ink and weight,
   the words around it quieter, so it reads as a claim and scans as data */
function Headline({ model }: { model: ModelInfo }) {
  const ours = model.results[model.model]
  if (!ours) return null
  // The best simple guess, e.g. "persistence (tomorrow = today)" -> "tomorrow = today"
  const [baseline] = Object.entries(model.results)
    .filter(([name]) => name !== model.model)
    .sort((a, b) => a[1].mae - b[1].mae)
  const baselineName = baseline?.[0].match(/\((.+)\)/)?.[1] ?? baseline?.[0]
  const [start, end] = model.test_period
  const strong = "font-medium text-foreground tabular-nums"

  return (
    <>
      <p className="mt-10 max-w-3xl text-2xl leading-snug font-light tracking-[-0.015em] text-pretty text-muted-foreground sm:text-[1.75rem]">
        On a typical day our forecast lands within{" "}
        <strong className={strong}>
          ±{Math.round(model.overall_expected_error)} AQI points
        </strong>
        . It names the right category{" "}
        <strong className={strong}>
          {percent(ours.category_accuracy)} of the time
        </strong>
        , and its misses are{" "}
        <strong className={strong}>
          {percent(model.mae_improvement_vs_best_baseline)} smaller
        </strong>{" "}
        than the simple guess &ldquo;{baselineName}&rdquo;.
      </p>
      <p className="mt-5 text-sm text-muted-foreground">
        Main test: {ours.n.toLocaleString("en-US")} county-days (one county on
        one day), {day(start)} to {day(end)}.
      </p>
    </>
  )
}

/* Every model type that was tried, as bars of typical miss (shorter is better) */
function Comparison({
  comparison,
  current,
}: {
  comparison: ModelComparison
  current?: string
}) {
  const models = [...comparison.models].sort((a, b) => a.mae - b.mae)
  const longest = Math.max(...models.map((m) => m.mae))

  return (
    <div className="mt-16">
      <h3 className="text-xl font-medium">
        We tried {models.length} kinds of models
      </h3>
      <p className="mt-1 text-sm text-muted-foreground">
        Typical miss in AQI points. A separate, earlier run scored every model
        on the same {comparison.n_test_days.toLocaleString("en-US")} county-days
        ({day(comparison.test_start)} to {day(comparison.test_end)}), so its
        numbers differ slightly from the main test above. Shorter is better.
      </p>
      <ol className="mt-6 flex flex-col gap-5">
        {models.map((m) => {
          // Only tag it when /api/model says which one it is; the best bar isn't
          // necessarily the one in use
          const used = current !== undefined && m.model === current
          return (
            <li
              key={m.model}
              title={`${m.model}: off by ${m.mae.toFixed(1)} AQI points on a typical day, right category ${percent(m.category_accuracy)} of the time`}
              className="grid gap-x-6 gap-y-2 sm:grid-cols-[17rem_1fr] sm:items-center"
            >
              <div>
                <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                  {m.model}
                  {used && (
                    <span className="rounded-full bg-accent px-2 py-0.5 text-xs text-primary">
                      Used for forecasts
                    </span>
                  )}
                </p>
                <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
                  {m.about}
                </p>
              </div>
              {/* Bar from the baseline with the value at its tip; 3.5rem is kept for the value */}
              <div className="flex items-center gap-2">
                <div
                  className={cn(
                    "h-3 rounded-r",
                    used ? "bg-primary" : "bg-muted-foreground/60",
                  )}
                  style={{
                    width: `calc((100% - 3.5rem) * ${m.mae / longest})`,
                  }}
                />
                <span
                  className={cn(
                    "text-sm tabular-nums",
                    used ? "font-semibold" : "text-muted-foreground",
                  )}
                >
                  ±{m.mae.toFixed(1)}
                </span>
              </div>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
