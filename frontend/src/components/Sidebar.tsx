"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { RiMicroscopeLine } from "@remixicon/react"
import { groups, href } from "@/lib/workspace"

export function Sidebar() {
  const pathname = usePathname()
  return (
    <aside className="sidebar">
      <Link href="/" className="brand">
        <span className="brand-icon"><RiMicroscopeLine size={23} aria-hidden="true" /></span>
        <span>SCCR Tumor Explorer<small>Canine oncology research</small></span>
      </Link>
      <nav className="workspace-navigation" aria-label="Research workspace">
        <Link href="/" className={pathname === "/" ? "nav-link" : "workspace-link"}
          aria-current={pathname === "/" ? "page" : undefined}>Home</Link>
        {groups.map(group => (
          <details key={`${group.label}:${pathname}`}
            open={group.entries.some(entry => href(entry) === pathname)}>
            <summary>{group.label}</summary>
            <ul>
              {group.entries.map(entry => {
                const route = href(entry)
                const active = pathname === route
                return (
                  <li key={entry.slug}>
                    <Link className={active ? "nav-link" : "workspace-link"}
                      aria-current={active ? "page" : undefined} href={route}>{entry.label}</Link>
                  </li>
                )
              })}
            </ul>
          </details>
        ))}
      </nav>
      <p className="sidebar-note">Mateus Nascimento Villela</p>
    </aside>
  )
}
