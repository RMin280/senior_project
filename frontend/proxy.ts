import { NextResponse, type NextRequest } from "next/server"
import { cleanZip } from "@/features/search/zip"

/* The home page's ZIP search is a plain GET form (`/?zip=75201`) until its script
   takes over, so a search sent before then, or without JavaScript, still opens the
   map. Done here rather than in the page so `/` can stay a static page. Anything left
   after cleaning goes to the map page, which says whether it's a Texas ZIP.

   ZIP pages aren't touched here: a bad or out-of-state ZIP gets the page's own
   "couldn't find that ZIP code" screen (status 200, with noindex). Forcing a 404
   status from here made Vercel serve the bare default 404 page instead. */
export function proxy(request: NextRequest) {
  const zip = cleanZip(request.nextUrl.searchParams.get("zip") ?? "")
  if (!zip) return NextResponse.next()
  const url = request.nextUrl.clone()
  url.pathname = `/map/${encodeURIComponent(zip)}`
  url.search = ""
  return NextResponse.redirect(url)
}

export const config = {
  matcher: [{ source: "/", has: [{ type: "query", key: "zip" }] }],
}
