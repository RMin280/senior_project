import type { Metadata } from "next"
import { Suspense } from "react"
import { Navbar } from "@/components/layout/navbar"
import {
  AccuracySection,
  AccuracySkeleton,
  CategoriesSection,
  FinePrintSection,
  HowSteps,
} from "@/features/how-it-works"

export const metadata: Metadata = { title: "How it works · Sylph" }

/* "How it works" in the navbar: where the data comes from, how the forecast is
   made, and how accurate it is. Only the accuracy numbers come from the API, so
   the rest of the page shows right away while they load. */
export default function HowItWorksPage() {
  return (
    <div className="atmosphere flex min-h-screen flex-col">
      <Navbar current="/accuracy" />

      <main className="flex flex-col pb-24">
        <header className="mx-auto w-full max-w-4xl px-4 pt-16 pb-8 sm:pt-20 sm:pb-10">
          <h1 className="text-4xl leading-[1.05] font-medium tracking-[-0.035em] text-balance sm:text-6xl">
            From air readings to tomorrow&apos;s forecast
          </h1>
          <p className="mt-5 max-w-2xl text-lg text-pretty text-muted-foreground">
            Sylph turns air quality readings for every Texas county into a
            next-day AQI forecast. Here&apos;s where the data comes from, how
            the forecast is made, and how often it&apos;s right.
          </p>
        </header>

        <HowSteps />

        <Suspense fallback={<AccuracySkeleton />}>
          <AccuracySection />
        </Suspense>

        <CategoriesSection />

        <FinePrintSection />
      </main>
    </div>
  )
}
