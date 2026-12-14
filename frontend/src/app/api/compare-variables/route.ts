import { registryRequest } from "@/lib/registry-server"

const upstreamPath = "/api/compare-variables"

async function proxy(path: string, init?: RequestInit) {
  try {
    const response = await registryRequest(path, init)
    return new Response(response.body, {
      status: response.status,
      headers: {
        "Content-Type": response.headers.get("Content-Type") ?? "application/json",
        "Cache-Control": "no-store",
      },
    })
  } catch {
    return Response.json({ detail: "The local registry API could not be reached." }, { status: 503 })
  }
}

export function GET() {
  return proxy(`${upstreamPath}/options`)
}

export async function POST(request: Request) {
  return proxy(upstreamPath, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: await request.text(),
  })
}
