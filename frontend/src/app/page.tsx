import Link from "next/link"
import { RiBarChartGroupedLine, RiFilter3Line, RiSearchLine } from "@remixicon/react"
import { Button } from "@/components/Button"

const tasks = [
  { title: "Browse records", href: "/records", icon: RiSearchLine,
    copy: "Find recorded diagnoses by tumour site, morphology, code or breed." },
  { title: "Compare variables", href: "/compare-variables", icon: RiBarChartGroupedLine,
    copy: "Cross-tabulate two characteristics and export the full comparison." },
  { title: "Build a cohort", href: "/tools/cohort-builder", icon: RiFilter3Line,
    copy: "Define eligibility rules for a population you can save and analyse again." },
]

export default function HomePage() {
  return (
    <>
      <header className="page-header">
        <h1>SCCR Tumor Explorer</h1>
        <p className="source-note">Swiss Canine Cancer Registry (2008–2020)</p>
      </header>
      <section aria-label="Start a task" className="home-tasks">
        {tasks.map(({ title, href, icon: Icon, copy }) => (
          <article key={href} className="panel home-task">
            <Icon size={25} aria-hidden="true" />
            <h2>{title}</h2>
            <p>{copy}</p>
            <Button asChild variant="secondary"><Link href={href}>{title}</Link></Button>
          </article>
        ))}
      </section>
      <section className="panel home-reference" aria-labelledby="reference-title">
        <div>
          <h2 id="reference-title">Try a reference comparison</h2>
          <p>Compare tumour morphology by diagnostic method in the 140 malignant records from dogs under age two.</p>
        </div>
        <Button asChild className="dashboard-primary">
          <Link href="/compare-variables?preset=young-malignant">Open reference comparison</Link>
        </Button>
      </section>
      <Link className="home-saved" href="/tools/saved-cohorts">Open saved cohorts</Link>
    </>
  )
}
