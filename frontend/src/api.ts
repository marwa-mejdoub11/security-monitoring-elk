export type Role = 'admin' | 'analyste' | 'lecteur'

export interface Session {
  token: string
  username: string
  role: Role
}

export interface Stats {
  total_logs: number
  failed: number
  success: number
  success_rate: number
  by_severity: Record<string, number>
  by_country: Record<string, number>
  top_failed_ips: Array<{ ip: string; failures: number }>
  per_hour: Array<{ hour: string; total: number; failed: number }>
}

export interface LogRow {
  id?: string
  '@timestamp'?: string
  status?: string
  username?: string
  source_ip?: string
  severity?: string
  country?: string
  message?: string
  event_type?: string
}

export interface SearchResponse {
  total: number
  page: number
  size: number
  pages: number
  message: string | null
  results: LogRow[]
  cached: boolean
}

export interface ApiFile {
  id: string
  filename: string
  file_type: string
  file_size: number
  upload_date: string
  status: string
  total_logs: number
  indexed_logs: number
}

interface ApiError {
  error?: string
  detail?: string
}

export async function apiRequest<T>(
  path: string,
  token: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers)
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (options.body && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(`/api${path}`, { ...options, headers })
  const responseText = await response.text()
  let payload: unknown = null
  if (responseText) {
    try {
      payload = JSON.parse(responseText) as unknown
    } catch {
      payload = responseText
    }
  }

  if (!response.ok) {
    const errorPayload = payload as ApiError | null
    const message = errorPayload && typeof errorPayload === 'object'
      ? errorPayload.detail ?? errorPayload.error
      : undefined
    throw new Error(message || `Erreur serveur (${response.status}).`)
  }

  return payload as T
}
