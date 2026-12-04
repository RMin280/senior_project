import { Navbar } from "@/components/layout/navbar"
import { Skeleton } from "@/components/ui/skeleton"

export default function Loading() {
  return (
    <div className="flex h-dvh flex-col">
      <main aria-busy="true" className="relative flex-1 bg-sky">
        {/* The nav floats where the map page puts it */}
        <Navbar className="absolute top-4 left-1/2 z-[1000] -translate-x-1/2 p-0 lg:max-xl:left-[432px] lg:max-xl:translate-x-0" />
        <div className="p-4 max-lg:pt-20 lg:absolute lg:top-4 lg:left-4 lg:w-[400px] lg:p-0">
          <Skeleton className="h-[560px] w-full rounded-2xl" />
        </div>
      </main>
    </div>
  )
}
