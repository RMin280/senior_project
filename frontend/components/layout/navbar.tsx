"use client"

import { useEffect, useSyncExternalStore } from "react"
import Link from "next/link"
import { WindIcon } from "@phosphor-icons/react/ssr"
import { cn } from "@/lib/utils"

// The air quality page (map or dashboard) last left for "How it works", so
// "Air quality" returns there instead of to the search
const LAST_PAGE = "last-air-quality-page"
// Read once per render; nothing else changes it while "How it works" is open
const noSubscribe = () => () => {}

export function Navbar({
  className,
  current = "/",
}: {
  className?: string
  /* href of the section you're in */
  current?: string
}) {
  // "/" on the server and in the air quality section; the remembered page in "How it works"
  const airQualityHref = useSyncExternalStore(
    noSubscribe,
    () =>
      current === "/accuracy" ? (sessionStorage.getItem(LAST_PAGE) ?? "/") : "/",
    () => "/",
  )

  useEffect(() => {
    if (current === "/accuracy") return
    // Any link to "How it works" (this nav or the dashboard's footer): note where we were.
    // Capture phase, so it runs before the link navigates.
    const remember = (event: MouseEvent) => {
      if ((event.target as Element).closest?.('a[href="/accuracy"]'))
        sessionStorage.setItem(
          LAST_PAGE,
          location.pathname + location.search,
        )
    }
    document.addEventListener("click", remember, true)
    return () => document.removeEventListener("click", remember, true)
  }, [current])

  const links = [
    { href: airQualityHref, section: "/", label: "Air quality" },
    { href: "/accuracy", section: "/accuracy", label: "How it works" },
  ]

  return (
    <header className={cn("flex justify-center px-4 pt-5", className)}>
      <nav
        aria-label="Main"
        className="material flex max-w-full items-center gap-1 overflow-x-auto rounded-full p-1.5"
      >
        <Link
          href="/"
          aria-label="Sylph home"
          className="flex size-10 flex-none items-center justify-center rounded-full text-primary hover:bg-muted"
        >
          <WindIcon size={20} aria-hidden />
        </Link>
        {links.map((link) => (
          <Link
            key={link.label}
            href={link.href}
            aria-current={link.section === current ? "page" : undefined}
            className="flex-none rounded-full px-4 py-2.5 text-sm font-medium whitespace-nowrap hover:bg-muted aria-[current=page]:bg-muted aria-[current=page]:font-semibold"
          >
            {link.label}
          </Link>
        ))}
      </nav>
    </header>
  )
}
