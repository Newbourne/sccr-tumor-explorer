import type { Metadata } from "next"
import { Sidebar } from "@/components/Sidebar"
import "./globals.css"

export const metadata: Metadata = {
  title: { default: "SCCR Tumor Explorer", template: "%s | SCCR Tumor Explorer" },
  description: "Research workspace for the Swiss Canine Cancer Registry.",
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body>
        <a className="skip-link" href="#main">Skip to content</a>
        <Sidebar />
        <main id="main" className="workspace">{children}</main>
      </body>
    </html>
  )
}
