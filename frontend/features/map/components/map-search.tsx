"use client"

import { useTransition, type SubmitEvent } from "react"
import { useRouter } from "next/navigation"
import {
  CircleNotchIcon,
  MagnifyingGlassIcon,
  MapPinIcon,
} from "@phosphor-icons/react"
import { cleanZip, keepZipDigits, ZIP_PATTERN } from "@/features/search"

/** Compact ZIP search that sits on top of the map. Empties itself after each search. */
export function MapSearch() {
  const router = useRouter()
  // The next ZIP's page takes a moment; spin the button until it shows
  const [searching, startTransition] = useTransition()

  function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const zip = cleanZip(String(new FormData(form).get("zip") ?? ""))
    startTransition(() => router.push(`/map/${zip}`))
    form.reset()
  }

  return (
    <form
      role="search"
      // Without the page's script, a plain GET to `/?zip=`, which redirects to the map
      action="/"
      method="get"
      onSubmit={handleSubmit}
      className="material material-field pointer-events-auto flex h-12 w-full max-w-xs items-center rounded-full"
    >
      <MapPinIcon
        size={18}
        className="ml-4 shrink-0 text-muted-foreground"
        aria-hidden
      />
      <input
        name="zip"
        required
        pattern={ZIP_PATTERN}
        onChange={keepZipDigits}
        inputMode="numeric"
        autoComplete="postal-code"
        title="Enter a 5-digit Texas ZIP code"
        aria-label="Search another ZIP code"
        placeholder="Search another ZIP code"
        className="h-full min-w-0 flex-1 bg-transparent px-2.5 text-sm tracking-wide outline-none placeholder:text-muted-foreground"
      />
      <button
        type="submit"
        disabled={searching}
        aria-label={searching ? "Searching" : "Search"}
        className="mr-1.5 flex size-9 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground hover:bg-primary/85 disabled:opacity-80"
      >
        {searching ? (
          <CircleNotchIcon size={16} weight="bold" className="animate-spin" />
        ) : (
          <MagnifyingGlassIcon size={16} weight="bold" />
        )}
      </button>
    </form>
  )
}
