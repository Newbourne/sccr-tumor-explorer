import { Comparison } from "./comparison"
import { source } from "@/lib/registry-comparison"

export default function CompareVariablesPage({ searchParams }: { searchParams: { preset?: string } }) {
  const reference = searchParams.preset === "young-malignant"
  return (
    <>
      <header className="page-header">
        <div className="title-row">
          <h1>Compare variables</h1>
        </div>
        <p>Cross-tabulate tumour characteristics within a selected cohort.</p>
        <p className="source-note">{source}</p>
      </header>
      <Comparison key={reference ? "reference" : "custom"} reference={reference} />
    </>
  )
}
