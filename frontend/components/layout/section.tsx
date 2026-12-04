import type { ReactNode } from "react"
import { cn } from "@/lib/utils"

type SectionProps = {
  id: string
  title: string
  description?: string
  /** Hero width (the dashboard); otherwise a reading column (How it works). */
  wide?: boolean
  children?: ReactNode
}

/** A page section as a frosted panel on the page's sky, like a module in a weather
    app. Panels stack with a short gap, so a page reads as one set of modules. */
export function Section({
  id,
  title,
  description,
  wide,
  children,
}: SectionProps) {
  return (
    <section
      aria-labelledby={id}
      className={cn(
        "mx-auto w-full px-4 py-2.5",
        wide ? "max-w-6xl lg:px-8" : "max-w-4xl",
      )}
    >
      <div className="material rounded-3xl px-6 py-8 sm:px-10 sm:py-10">
        <h2
          id={id}
          className="text-2xl leading-tight font-medium tracking-[-0.02em] text-balance sm:text-3xl"
        >
          {title}
        </h2>
        {description && (
          <p className="mt-2 max-w-2xl text-pretty text-muted-foreground">
            {description}
          </p>
        )}
        {children}
      </div>
    </section>
  )
}
