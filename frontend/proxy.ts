import { NextResponse, type NextRequest } from "next/server"
import { cleanZip } from "@/features/search/zip"
import { isTexasZipRange } from "@/lib/zip"

/* ZIP pages stream (the loading skeleton first, then the data), and once streaming
   starts the status is fixed at 200, so a notFound() in the page can't make it a 404.
   A ZIP that can't be a Texas one (not 5 digits, or another state's prefix) gets its
   404 status here, before rendering; the page still renders its not-found screen.
   Texas-looking ZIPs the API doesn't know still get that screen (with noindex) from
   the page itself: checking those here would cost an uncached API call per view. */
export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl
  if (pathname === "/") return searchRedirect(request)
  if (isTexasZipRange(zipFromPath(pathname))) {
    return NextResponse.next()
  }
  return NextResponse.next({ status: 404 })
}

/* The home page's ZIP search is a plain GET form (`/?zip=75201`) until its script
   takes over, so a search sent before then, or without JavaScript, still opens the
   map. Done here rather than in the page so `/` can stay a static page. Anything left
   after cleaning goes to the map page, which says whether it's a Texas ZIP. */
function searchRedirect(request: NextRequest) {
  const zip = cleanZip(request.nextUrl.searchParams.get("zip") ?? "")
  if (!zip) return NextResponse.next()
  const url = request.nextUrl.clone()
  url.pathname = `/map/${encodeURIComponent(zip)}`
  url.search = ""
  return NextResponse.redirect(url)
}

function zipFromPath(pathname: string) {
  const segment = pathname.split("/")[2] ?? ""
  try {
    return decodeURIComponent(segment)
  } catch {
    return segment // malformed %-escapes: not a ZIP either way
  }
}

export const config = {
  matcher: [
    "/zipcodes/:zip",
    "/map/:zip",
    { source: "/", has: [{ type: "query", key: "zip" }] },
  ],
}
