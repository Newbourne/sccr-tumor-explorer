import { notFound } from "next/navigation"
import { Button } from "@/components/Button"
import { tools } from "@/lib/workspace"

export const dynamic = "force-dynamic"

export default async function ToolPage({ params }: { params: { tool: string } }) {
  const tool = params.tool === "records-detail"
    ? { label: "Browse Records" }
    : tools.find(({ slug }) => slug === params.tool)
  if (!tool) notFound()

  const url = new URL("/", process.env.SCCR_STREAMLIT_URL || "http://127.0.0.1:8501")
  url.searchParams.set("view", tool.label)
  const embedded = new URL(url)
  embedded.searchParams.set("embed", "true")
  embedded.searchParams.set("workspace", "true")
  const running = await fetch(new URL("/_stcore/health", url), {
    cache: "no-store", signal: AbortSignal.timeout(3000),
  }).then(response => response.ok, () => false)

  return (
    <>
      <header className="page-header">
        <h1>{tool.label}</h1>
        <p>This workspace runs in the local Streamlit research engine.</p>
      </header>
      <div className="actions dashboard-actions">
        <Button asChild variant="secondary">
          <a href={url.href} target="_blank" rel="noreferrer">Open in Streamlit</a>
        </Button>
      </div>
      {running ? (
        <iframe className="research-frame" title={`${tool.label} in Streamlit`} src={embedded.href} />
      ) : <p className="status-error" role="alert">Streamlit is unavailable. Start the local Streamlit application and reload this page.</p>}
    </>
  )
}
