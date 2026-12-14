"use client"

import { useEffect, useState } from "react"
import { RiArrowLeftRightLine, RiDownloadLine, RiFilter3Line } from "@remixicon/react"
import { Button } from "@/components/Button"
import {
  behaviourLabels, download, downloadCsv, readRegistry, source,
  type Cell, type Cohort, type ComparisonResult, type Options,
} from "@/lib/registry-comparison"

const AGE = "Age at diagnosis"
const MORPHOLOGY = "Tumour morphology"
const METHOD = "Diagnostic method"
const BEHAVIOUR = "Tumor biological behavior"
const MEASURES = ["Records", "Row %", "Column %", "Distinct dogs"] as const
const DISPLAY_LIMIT = 15
const EMPTY: Cohort = { filters: {}, age_bands: [], search: "" }
const YOUNG_MALIGNANT: Cohort = { ...EMPTY, filters: { [BEHAVIOUR]: [3] }, age_bands: ["<1 year", "1–<2 years"] }
const integer = new Intl.NumberFormat("en-US")
type Measure = typeof MEASURES[number]
type RequestState<T> = { data: T; error?: never } | { data?: never; error: string }

function failure(error: unknown) {
  return error instanceof Error ? error.message : "The registry API is unavailable."
}

function filterLabels(cohort: Cohort) {
  const labels = Object.entries(cohort.filters).map(([field, values]) => {
    if (field === BEHAVIOUR) return values.map(value => behaviourLabels[Number(value)]).join(", ")
    return field === "Analysis" ? `Diagnostic method · ${values.join(", ")}` : `${field} · ${values.join(", ")}`
  })
  if (cohort.age_bands.length) labels.push(`Age · ${cohort.age_bands.join(", ")}`)
  if (cohort.search) labels.push(`Search · ${cohort.search}`)
  if (cohort.diagnosis_years) labels.push(`Year · ${cohort.diagnosis_years[0]}`)
  return labels
}

function CellValue({ cell, measure }: { cell: Cell; measure: Measure }) {
  if (measure === "Records") return integer.format(cell.records)
  if (measure === "Distinct dogs") return integer.format(cell.distinct_dogs)
  const [percent, denominator] = measure === "Row %"
    ? [cell.row_percent, cell.row_records]
    : [cell.column_percent, cell.column_records]
  return <>
    {percent === null ? "Not available" : `${percent.toFixed(2)}%`}
    <small>{integer.format(cell.records)} / {integer.format(denominator)}</small>
  </>
}

function ResultsTable({ result, measure }: { result: ComparisonResult; measure: Measure }) {
  const rows = result.row_categories.slice(0, DISPLAY_LIMIT)
  const columns = result.column_categories.slice(0, DISPLAY_LIMIT)
  const grid = new Map<string, Map<string, Cell>>(rows.map(row => [row, new Map()]))
  const columnsShown = new Set(columns)
  for (const cell of result.cells) {
    if (columnsShown.has(cell.column_category)) grid.get(cell.row_category)?.set(cell.column_category, cell)
  }
  const firstRow = grid.get(rows[0])!
  return (
    <>
      {(rows.length < result.row_categories.length || columns.length < result.column_categories.length) && (
        <p className="table-note">Showing {rows.length} of {result.row_categories.length} rows and {columns.length} of {result.column_categories.length} columns. Percentages and CSV cover the full cohort.</p>
      )}
      <div className="table-scroll" role="region" aria-labelledby="results-title" tabIndex={0}>
        <table>
          <caption className="sr-only">{measure} by {result.rows} and {result.columns}</caption>
          <thead><tr>
            <th scope="col">{result.rows}</th>
            {columns.map(column => (
              <th key={column} scope="col">{column}
                <small>{integer.format(firstRow.get(column)!.column_records)} records</small>
              </th>
            ))}
          </tr></thead>
          <tbody>
            {rows.map(row => {
              const cells = grid.get(row)!
              return (
                <tr key={row}>
                  <th scope="row">{row}<small>{integer.format(cells.get(columns[0])!.row_records)} records</small></th>
                  {columns.map(column => <td key={column}><CellValue cell={cells.get(column)!} measure={measure} /></td>)}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </>
  )
}

export function Comparison({ reference = false }: { reference?: boolean }) {
  const initial = reference ? YOUNG_MALIGNANT : EMPTY
  const [axes, setAxes] = useState(reference ? { rows: MORPHOLOGY, columns: METHOD } : { rows: AGE, columns: MORPHOLOGY })
  const [draft, setDraft] = useState<Cohort>(initial)
  const [cohort, setCohort] = useState<Cohort>(initial)
  const [measure, setMeasure] = useState<Measure>("Records")
  const [attempt, setAttempt] = useState(0)
  const [options, setOptions] = useState<RequestState<Options>>()
  const [response, setResponse] = useState<{ key: string } & RequestState<ComparisonResult>>()
  const body = JSON.stringify({ ...axes, cohort })
  const key = `${attempt}:${body}`

  useEffect(() => {
    const controller = new AbortController()
    readRegistry<Options>({ signal: controller.signal }).then(
      data => { if (!controller.signal.aborted) setOptions({ data }) },
      error => { if (!controller.signal.aborted) setOptions({ error: failure(error) }) },
    )
    return () => controller.abort()
  }, [attempt])

  useEffect(() => {
    if (!options?.data) return
    const controller = new AbortController()
    readRegistry<ComparisonResult>({
      method: "POST", headers: { "Content-Type": "application/json" }, body, signal: controller.signal,
    }).then(
      data => { if (!controller.signal.aborted) setResponse({ key, data }) },
      error => { if (!controller.signal.aborted) setResponse({ key, error: failure(error) }) },
    )
    return () => controller.abort()
  }, [body, key, options])

  const current = response?.key === key ? response : undefined
  const result = current?.data
  const error = options?.error ?? current?.error
  const active = result ? filterLabels(result.applied_filters) : []
  const hasEdits = JSON.stringify(draft) !== JSON.stringify(cohort)
  const pickAxes = (rows: string, columns: string) => setAxes({ rows, columns })

  function updateFilter(field: string, value: string | number | null) {
    setDraft(previous => ({
      ...previous, filters: { ...previous.filters, [field]: value === null ? [] : [value] },
    }))
  }

  return (
    <>
      <details className="panel cohort-controls">
        <summary><RiFilter3Line size={18} aria-hidden="true" /> Cohort filters{hasEdits && <span>Unapplied changes</span>}</summary>
        <form onSubmit={event => { event.preventDefault(); setCohort(draft) }}>
          <div className="filter-grid">
            <label>Search the cohort
              <input className="text-field" maxLength={200} value={draft.search}
                onChange={event => setDraft({ ...draft, search: event.target.value })} />
            </label>
            <label>Tumour behaviour
              <select value={draft.filters[BEHAVIOUR]?.[0] ?? ""}
                onChange={event => updateFilter(BEHAVIOUR, event.target.value === "" ? null : Number(event.target.value))}>
                <option value="">All values</option>
                {behaviourLabels.map((label, index) => <option key={label} value={index}>{label}</option>)}
              </select>
            </label>
            <label>Diagnostic method
              <select value={draft.filters.Analysis?.[0] ?? ""}
                onChange={event => updateFilter("Analysis", event.target.value || null)}>
                <option value="">All values</option>
                <option>Cytology</option><option>Histopathology</option>
              </select>
            </label>
            <label>Sex
              <select value={draft.filters.Sex?.[0] ?? ""}
                onChange={event => updateFilter("Sex", event.target.value || null)}>
                <option value="">All values</option>
                <option value="female">Female</option><option value="male">Male</option>
              </select>
            </label>
            <label>Diagnosis year
              <select value={draft.diagnosis_years?.[0] ?? ""} onChange={event => {
                const year = Number(event.target.value)
                setDraft({ ...draft, diagnosis_years: year ? [year, year] : null })
              }}>
                <option value="">All years</option>
                {Array.from({ length: 13 }, (_, index) => 2008 + index).map(year => <option key={year}>{year}</option>)}
              </select>
            </label>
          </div>
          <fieldset className="age-fieldset">
            <legend>Age at diagnosis</legend>
            <div className="age-options">
              {options?.data?.age_bands.map(band => (
                <label key={band}>
                  <input type="checkbox" checked={draft.age_bands.includes(band)} onChange={event =>
                    setDraft({ ...draft, age_bands: event.target.checked
                      ? [...draft.age_bands, band] : draft.age_bands.filter(value => value !== band) })} />
                  {band}
                </label>
              ))}
            </div>
          </fieldset>
          <div className="actions">
            <Button className="export-button" type="submit" disabled={!hasEdits}>Apply filters</Button>
            <Button variant="ghost" type="button" onClick={() => { setDraft(EMPTY); setCohort(EMPTY) }}>Reset filters</Button>
          </div>
        </form>
      </details>

      <section className="panel" aria-labelledby="variables-title">
        <div className="panel-heading">
          <h2 id="variables-title">Variables</h2>
          <Button variant="secondary" onClick={() => pickAxes(axes.columns, axes.rows)}>
            <RiArrowLeftRightLine size={16} aria-hidden="true" /> Swap variables
          </Button>
        </div>
        <div className="axis-grid">
          <label>Rows
            <select value={axes.rows} onChange={event => pickAxes(event.target.value, axes.columns)}>
              {(options?.data?.variables ?? [axes.rows]).filter(variable => variable !== axes.columns)
                .map(variable => <option key={variable}>{variable}</option>)}
            </select>
          </label>
          <label>Columns
            <select value={axes.columns} onChange={event => pickAxes(axes.rows, event.target.value)}>
              {(options?.data?.variables ?? [axes.columns]).filter(variable => variable !== axes.rows)
                .map(variable => <option key={variable}>{variable}</option>)}
            </select>
          </label>
          <label>Measure
            <select value={measure} onChange={event => setMeasure(event.target.value as Measure)}>
              {MEASURES.map(option => <option key={option}>{option}</option>)}
            </select>
          </label>
        </div>
        <div className="actions">
          <Button variant="secondary" onClick={() => pickAxes(AGE, MORPHOLOGY)}>Age × Tumour morphology</Button>
          <Button variant="secondary" onClick={() => pickAxes(MORPHOLOGY, METHOD)}>Tumour morphology × Diagnostic method</Button>
        </div>
      </section>

      <section className="panel active-filters" aria-labelledby="active-title" aria-live="polite">
        <h2 id="active-title">Active filters</h2>
        {!result ? <p>{error ? "Results unavailable" : "Waiting for registry results"}</p>
          : active.length ? <ul>{active.map(label => <li key={label}>{label}</li>)}</ul>
          : <p>None · Full registry</p>}
      </section>
      <dl className="metrics" aria-label="Cohort summary" aria-live="polite">
        <div><dt>Tumour records</dt><dd>{result ? integer.format(result.records) : "—"}</dd></div>
        <div><dt>Distinct dogs</dt><dd>{result ? integer.format(result.distinct_dogs) : "—"}</dd></div>
      </dl>

      <section className="panel results" aria-labelledby="results-title" aria-busy={!current && !error}>
        <div className="panel-heading">
          <div>
            <h2 id="results-title">Cross-tabulation</h2>
            <p>{axes.rows} × {axes.columns}</p>
          </div>
          <div className="actions">
            <Button className="export-button" disabled={!result}
              onClick={() => result && downloadCsv(result)}>
              <RiDownloadLine size={16} aria-hidden="true" /> Download CSV
            </Button>
            <Button variant="secondary" disabled={!result} onClick={() => result &&
              download("sccr-variable-comparison.json", "application/json", JSON.stringify({
                source, rows: result.rows, columns: result.columns,
                filters: result.applied_filters, measure, age_bands: options?.data?.age_bands,
              }, null, 2))}>Download settings</Button>
          </div>
        </div>
        {error ? (
          <div className="status-error" role="alert">
            <p>{error}</p>
            <Button variant="secondary" onClick={() => { setOptions(undefined); setAttempt(attempt + 1) }}>Retry</Button>
          </div>
        ) : !result ? <p role="status" className="empty">Loading registry comparison…</p>
          : result.records ? <ResultsTable result={result} measure={measure} />
          : <p role="status" className="empty">No registry records match the active filters.</p>}
        <p className="interpretation">A dog can contribute to several cells. This table describes the selected records. Associations do not imply causality, population risk or diagnostic accuracy.</p>
      </section>
    </>
  )
}
