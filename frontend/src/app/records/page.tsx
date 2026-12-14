import type { Metadata } from "next"
import Link from "next/link"
import { Button } from "@/components/Button"
import { registryData } from "@/lib/registry-server"

export const metadata: Metadata = { title: "Browse Records" }
export const dynamic = "force-dynamic"

const labels = ["Diagnosis", "Tumour site", "Topography code", "Morphology", "Breed", "Sex", "Behaviour"]
const number = new Intl.NumberFormat("en-US")
type Records = { total: number; page: number; page_size: number; fields: string[];
  records: ({ id: number } & Record<string, string | number | null>)[] }

function pageLink(query: string, page: number) {
  return `/records?${new URLSearchParams({ q: query, page: String(page) })}`
}

export default async function RecordsPage({ searchParams }: { searchParams: { q?: string; page?: string } }) {
  const query = typeof searchParams.q === "string" ? searchParams.q.slice(0, 200).trim() : ""
  const requested = Number(searchParams.page ?? "0")
  const page = Number.isInteger(requested) && requested >= 0 && requested <= 10000 ? requested : 0
  const params = new URLSearchParams({ query, page: String(page) })
  const data = await registryData<Records>(`/api/registry/records?${params}`)
  return (
    <>
      <header className="page-header">
        <h1>Browse Records</h1>
        <p>Search the registry by tumour site, morphology, code or breed.</p>
      </header>
      <section className="panel">
        <form className="record-search" action="/records">
          <label>Search the registry<input className="text-field" name="q" maxLength={200} defaultValue={query} key={query} /></label>
          <Button type="submit" className="dashboard-primary">Search</Button>
          {query && <Button asChild variant="secondary"><Link href="/records">Clear search</Link></Button>}
        </form>
      </section>
      {data ? <section className="panel" aria-labelledby="records-title">
        <div className="panel-heading">
          <div>
            <h2 id="records-title">Matching records</h2>
            <p>{data.total
              ? `Showing ${number.format(data.page * data.page_size + 1)}–${number.format(Math.min(data.total, (data.page + 1) * data.page_size))} of ${number.format(data.total)} records`
              : "No registry records match this search."}</p>
          </div>
          <Button asChild variant="secondary"><Link href="/tools/records-detail">Filters, record details and CSV</Link></Button>
        </div>
        {data.records.length > 0 && <>
          <div className="table-scroll registry-records" role="region" aria-labelledby="records-title" tabIndex={0}>
            <table>
              <thead><tr><th scope="col">Source row</th>{labels.map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
              <tbody>{data.records.map(record => <tr key={record.id}>
                <th scope="row">{record.id}</th>
                {data.fields.map(field => <td key={field}>{record[field] ?? "—"}</td>)}
              </tr>)}</tbody>
            </table>
          </div>
          <nav className="actions dashboard-actions" aria-label="Record pages">
            {data.page > 0 && <Button asChild variant="secondary"><Link href={pageLink(query, data.page - 1)}>Previous page</Link></Button>}
            {(data.page + 1) * data.page_size < data.total &&
              <Button asChild variant="secondary"><Link href={pageLink(query, data.page + 1)}>Next page</Link></Button>}
          </nav>
        </>}
      </section> : <div role="alert" className="status-error">The registry API is unavailable. Start FastAPI and reload this page.</div>}
    </>
  )
}
