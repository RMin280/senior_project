import { Suspense } from "react"
import { connection } from "next/server"
import { Navbar } from "@/components/layout/navbar"
import { AqiHeatmap } from "@/features/map"
import { ZipSearch } from "@/features/search"
import { getMapPoints } from "@/lib/api"
import { formatApiDate } from "@/lib/utils"

/* Landing: the promise and the ZIP search on the left, today's air across Texas on
   the right, so the first thing a visitor sees is the product working. */
/* A search sent before the page's script runs (`/?zip=75201`) is redirected to the
   map by proxy.ts, so this page stays static. */
export default function Home() {
  return (
    <div className="atmosphere flex min-h-[100dvh] flex-1 flex-col">
      <Navbar />
      <main className="mx-auto grid w-full max-w-7xl flex-1 content-center items-center gap-6 px-6 pt-12 pb-8 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:gap-4 lg:py-10 lg:pl-16">
        <div className="flex flex-col items-start">
          <h1 className="text-5xl leading-[1.02] font-medium tracking-[-0.04em] text-balance sm:text-6xl xl:text-7xl">
            Know the air you breathe.
          </h1>
          <p className="mt-5 max-w-md text-lg text-muted-foreground">
            The air quality forecast system for Texans.
          </p>
          <ZipSearch />
        </div>

        <figure className="relative m-0 h-[19rem] sm:h-[28rem] lg:h-[min(40rem,72dvh)]">
          <Suspense fallback={null}>
            <LiveMap />
          </Suspense>
        </figure>
      </main>
      <footer className="px-6 pb-4 text-xs text-muted-foreground">
        Data from Google&apos;s Air Quality API and the U.S. EPA
      </footer>
    </div>
  )
}

/* Today's readings, fetched per visit (not baked in at build time) */
async function LiveMap() {
  await connection()
  // The search still works without the API; the map just stays empty
  const points = await getMapPoints().catch(() => null)
  if (!points) return null
  return (
    <>
      {/* The neighboring states fade out toward the box's edges instead of stopping at them */}
      <div className="h-full [mask-image:linear-gradient(to_right,transparent,black_10%,black_90%,transparent),linear-gradient(to_bottom,transparent,black_10%,black_90%,transparent)] [mask-composite:intersect]">
        <AqiHeatmap sites={points.sites} plain preview />
      </div>
      <figcaption className="absolute right-2 bottom-0 text-xs text-muted-foreground">
        Readings for{" "}
        {formatApiDate(points.date, { month: "short", day: "numeric" })}.
        Shading blends between counties.
      </figcaption>
    </>
  )
}
