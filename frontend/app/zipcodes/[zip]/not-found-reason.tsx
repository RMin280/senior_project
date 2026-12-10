"use client"

import { useParams } from "next/navigation"
import { zipNotFoundReason } from "@/lib/zip"

/* Why the ZIP wasn't found. not-found.tsx gets no params, so this reads the ZIP from
   the URL: "We only cover Texas" is wrong for input that isn't a ZIP code at all. */
export function NotFoundReason() {
  const { zip } = useParams<{ zip?: string }>()
  const reason = zipNotFoundReason(decodeZip(zip ?? ""))
  return reason === "format"
    ? "ZIP codes are 5 digits, like 78701."
    : "We only cover Texas. Try another Texas ZIP code."
}

function decodeZip(zip: string) {
  try {
    return decodeURIComponent(zip)
  } catch {
    return zip
  }
}
