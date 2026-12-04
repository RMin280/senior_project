import Link from "next/link"
import { WindIcon } from "@phosphor-icons/react/ssr"
import { cn } from "@/lib/utils"

/* The centered pill nav (from the Sylphio design), on every page: the app icon,
   then the sections, with the page you're on marked. */
const links = [
  { href: "/", label: "Air quality" },
  { href: "/accuracy", label: "How it works" },
]

export function Navbar({
  className,
  current = "/",
}: {
  className?: string
  /* href of the section you're in */
  current?: string
}) {
  return (
    <header className={cn("flex justify-center px-4 pt-5", className)}>
      <nav
        aria-label="Main"
        className="flex max-w-full items-center gap-1 overflow-x-auto rounded-full border bg-card p-1.5 font-display shadow-raised"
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
            aria-current={link.href === current ? "page" : undefined}
            className="flex-none rounded-full px-4 py-2.5 text-sm font-medium whitespace-nowrap hover:bg-muted aria-[current=page]:bg-muted aria-[current=page]:font-semibold"
          >
            {link.label}
          </Link>
        ))}
      </nav>
    </header>
  )
}
