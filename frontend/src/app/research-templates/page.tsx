import Link from "next/link"
import { Button } from "@/components/Button"
import { researchTemplates } from "@/lib/workspace"

export default function ResearchTemplatesPage() {
  return (
    <>
      <header className="page-header">
        <h1>Research Templates</h1>
        <p>Choose a predefined registry analysis or start from an editable investigation preset.</p>
      </header>
      <div className="home-tasks">
        {researchTemplates.map(template => (
          <article className="panel home-task" key={template.slug}>
            <h2>{template.label}</h2>
            <p>{template.description}</p>
            <Button asChild variant="secondary"><Link href={`/tools/${template.slug}`}>Open {template.label}</Link></Button>
          </article>
        ))}
      </div>
      <Button asChild variant="secondary"><Link href="/tools/research-templates">Editable investigation presets</Link></Button>
    </>
  )
}
