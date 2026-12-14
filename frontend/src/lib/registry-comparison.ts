export const endpoint = "/api/compare-variables"
export const source = "Swiss Canine Cancer Registry (2008–2020)"
export const behaviourLabels = ["/0 Benign", "/1 Uncertain", "/2 In situ", "/3 Malignant"]

export type Options = { variables: string[]; age_bands: string[] }
export type Cohort = {
  filters: Record<string, (string | number)[]>
  age_bands: string[]
  search: string
  diagnosis_years?: [number, number] | null
}

export type Cell = {
  row_category: string
  column_category: string
  records: number
  distinct_dogs: number
  row_records: number
  column_records: number
  row_distinct_dogs: number
  column_distinct_dogs: number
  row_percent: number | null
  column_percent: number | null
}

export type ComparisonResult = {
  rows: string
  columns: string
  row_categories: string[]
  column_categories: string[]
  records: number
  distinct_dogs: number
  applied_filters: Cohort
  cells: Cell[]
}

export async function readRegistry<T>(init: RequestInit): Promise<T> {
  const response = await fetch(endpoint, { ...init, cache: "no-store" })
  if (!response.ok) {
    throw new Error(response.status === 422
      ? "The registry API rejected these filters. Check the selections and try again."
      : "The registry API is unavailable. Check that FastAPI is running and can open tumors.sqlite3.")
  }
  return response.json()
}

export function download(filename: string, type: string, content: string) {
  const url = URL.createObjectURL(new Blob([content], { type }))
  const link = document.createElement("a")
  link.href = url
  link.download = filename
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function downloadCsv(result: ComparisonResult) {
  const headers = ["Data source", "Row variable", "Column variable", "Row category", "Column category",
    "Records", "Distinct dogs", "Row denominator", "Column denominator",
    "Row distinct dogs", "Column distinct dogs", "Row %", "Column %"]
  const rows = result.cells.map(cell => [
    source, result.rows, result.columns, cell.row_category, cell.column_category,
    cell.records, cell.distinct_dogs, cell.row_records, cell.column_records,
    cell.row_distinct_dogs, cell.column_distinct_dogs, cell.row_percent, cell.column_percent,
  ])
  download("sccr-variable-comparison.csv", "text/csv;charset=utf-8", "\uFEFF" +
    [headers, ...rows].map(line => line.map(value =>
      `"${String(value ?? "").replaceAll('"', '""')}"`,
    ).join(",")).join("\r\n"))
}
