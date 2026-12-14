export function registryRequest(path: string, init?: RequestInit) {
  const base = process.env.SCCR_API_URL || "http://127.0.0.1:8000"
  return fetch(new URL(path, base), {
    ...init,
    cache: "no-store",
    signal: AbortSignal.timeout(30_000),
  })
}

export async function registryData<T>(path: string): Promise<T | null> {
  try {
    const response = await registryRequest(path)
    if (response.ok) return await response.json()
  } catch {
    // The page offers a retry when the local API is unavailable.
  }
  return null
}
