import type { Metadata } from "next"
import Link from "next/link"
import { Button } from "@/components/Button"
import { LineChart } from "@/components/LineChart"
import { registryData } from "@/lib/registry-server"
import { source } from "@/lib/registry-comparison"

export const metadata: Metadata = { title: "Registry Overview" }
export const dynamic = "force-dynamic"
const count = new Intl.NumberFormat("en-US")

type Overview = {
  summary: { records: number; dogs: number; breeds: number; missing_ages: number; missing_ids: number }
  years: { Year: string | null; Records: number; Dogs: number }[]
  regions: { Region: string | null; Records: number; Dogs: number }[]
}

export default async function OverviewPage() {
  const data = await registryData<Overview>("/api/registry/overview")
  const dated = data?.years.flatMap(({ Year, Records }) => Year ? [{ year: Year, Records }] : []) ?? []
  return (
    <>
      <header className="page-header">
        <h1>Registry Overview</h1>
        <p className="source-note">{source}</p>
      </header>
      <div className="actions dashboard-actions">
        <Button asChild className="dashboard-primary"><Link href="/records">Browse records</Link></Button>
        <Button asChild variant="secondary"><Link href="/compare-variables">Compare variables</Link></Button>
        <Button asChild variant="secondary"><Link href="/tools/new-investigation">New investigation</Link></Button>
      </div>
      {data ? (
        <>
          <dl className="metrics overview-metrics" aria-label="Registry totals">
            <div><dt>Tumour records</dt><dd>{count.format(data.summary.records)}</dd></div>
            <div><dt>Distinct dogs</dt><dd>{count.format(data.summary.dogs)}</dd></div>
            <div><dt>Grouped breeds</dt><dd>{count.format(data.summary.breeds)}</dd></div>
          </dl>
          <div className="overview-grid">
            <section className="panel" aria-labelledby="yearly">
              <div className="panel-heading"><h2 id="yearly">Records by diagnosis year</h2></div>
              {dated.length > 0 ? <>
                <LineChart className="h-64" data={dated} index="year" categories={["Records"]}
                  colors={["emerald"]} showLegend={false} />
                <details className="overview-values">
                  <summary>View yearly counts</summary>
                  <dl>{dated.map(year => <div key={year.year}><dt>{year.year}</dt><dd>{count.format(year.Records)}</dd></div>)}</dl>
                </details>
              </> : <p>No records with a diagnosis year.</p>}
              <p className="interpretation">Annual registry counts describe submissions by diagnosis year.</p>
            </section>
            <section className="panel" aria-labelledby="regions">
              <div className="panel-heading"><h2 id="regions">Most recorded anatomical regions</h2></div>
              <div className="table-scroll">
                <table>
                  <thead><tr><th scope="col">Region</th><th scope="col">Records</th><th scope="col">Distinct dogs</th></tr></thead>
                  <tbody>{data.regions.map(({ Region, Records, Dogs }) => (
                    <tr key={Region ?? "missing"}><th scope="row">{Region ?? "Missing"}</th>
                      <td>{count.format(Records)}</td><td>{count.format(Dogs)}</td></tr>
                  ))}</tbody>
                </table>
              </div>
            </section>
          </div>
        </>
      ) : <div role="alert" className="status-error">The registry API is unavailable. Start FastAPI and reload this page.</div>}
    </>
  )
}
