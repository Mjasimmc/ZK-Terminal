export const apiPath = (path: string) => '/api/' + path

export async function request<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const deadline = AbortSignal.timeout(30000)
  const response = await fetch(apiPath(path), {
    method: body === undefined ? 'GET' : 'POST',
    body: body === undefined ? undefined : JSON.stringify(body),
    headers: { 'Content-Type': 'application/json', 'X-Eezee-Local': '1' },
    cache: 'no-store',
    signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
  })
  if (!response.ok) {
    const detail = (await response.json().catch(() => ({}))).detail
    throw Error(typeof detail === 'string' ? detail : detail?.[0]?.msg ?? 'Local operation failed')
  }
  return response.json()
}
