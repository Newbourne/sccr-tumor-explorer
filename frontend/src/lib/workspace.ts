const registry = [
  { slug: "overview", label: "Registry Overview", native: true },
  { slug: "records", label: "Browse Records", native: true },
  { slug: "dog-timeline", label: "Dog Timeline" },
]

export const groups = [
  { label: "Explore", entries: registry },
  { label: "Analyse", entries: [
    { slug: "compare-variables", label: "Compare Variables", native: true },
    { slug: "cohort-builder", label: "Cohort Builder" },
    { slug: "new-investigation", label: "New Investigation" },
    { slug: "statistical-analysis", label: "Statistical Analysis" },
    { slug: "research-templates", label: "Research Templates", native: true },
  ] },
  { label: "Saved Work", entries: [
    { slug: "saved-cohorts", label: "Saved Cohorts" },
    { slug: "saved-analyses", label: "Saved Analyses" },
    { slug: "revision-history", label: "Revision History" },
  ] },
  { label: "Help", entries: [
    { slug: "getting-started", label: "Getting Started" },
    { slug: "research-workflows", label: "Research Workflows" },
    { slug: "statistical-glossary", label: "Statistical Glossary" },
    { slug: "dataset", label: "Dataset Documentation" },
    { slug: "citation", label: "About & Citation" },
  ] },
]

export const researchTemplates = [
  { slug: "young-onset", label: "Young-onset Tumour Profile", description: "Compare the malignant tumour profiles of dogs under two and the adult reference group." },
  { slug: "breed-comparison", label: "Breed Comparison", description: "Explore differences in recorded tumour categories across breeds." },
  { slug: "diagnostic-method", label: "Diagnostic Method Comparison", description: "Compare the malignant proportion when restricting the cohort to histopathology." },
  { slug: "temporal-trends", label: "Temporal Trends", description: "Explore how recorded diagnoses are distributed across years." },
]

export const tools = [
  ...groups.flatMap(({ entries }) => entries).filter(entry => !("native" in entry && entry.native)),
  ...researchTemplates,
  { slug: "research-templates", label: "Research Templates" },
]

export function href(entry: { slug: string; native?: boolean }) {
  return entry.native ? `/${entry.slug}` : `/tools/${entry.slug}`
}
