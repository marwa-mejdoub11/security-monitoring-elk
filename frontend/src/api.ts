export type Role = 'admin' | 'analyste' | 'lecteur'

export interface Session {
  token: string
  username: string
  role: Role
}

export interface Stats {
  total_logs: number
  logs_today: number
  files_count: number
  failed: number
  success: number
  success_rate: number
  by_severity: Record<string, number>
  by_country: Record<string, number>
  top_failed_ips: Array<{ ip: string; failures: number }>
  activity: Array<{ date: string; success: number; failed: number }>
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
  uploaded_by?: string
  status: string
  total_logs: number
  indexed_logs: number
}

export interface FilesResponse {
  total: number
  page: number
  pages: number
  files: ApiFile[]
}

export type SearchFilters = {
  q: string
  ip: string
  status: string
  severity: string
  country: string
  username: string
  date_from: string
  date_to: string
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

  if (response.status === 401 && token) window.dispatchEvent(new Event('session-expired'))
  if (!response.ok) {
    const errorPayload = payload as ApiError | null
    const message = errorPayload && typeof errorPayload === 'object'
      ? errorPayload.detail ?? errorPayload.error
      : undefined
    throw new Error(message || `Erreur serveur (${response.status}).`)
  }

  return payload as T
}

/** Envoi d'un fichier avec progression (fetch ne la fournit pas). */
export function uploadFile<T>(file: File, token: string, onProgress: (percent: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest()
    request.open('POST', '/api/upload')
    request.setRequestHeader('Authorization', `Bearer ${token}`)
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100))
    }
    request.onerror = () => reject(new Error('Connexion au serveur impossible.'))
    request.onload = () => {
      let payload: (T & ApiError) | null = null
      try {
        payload = JSON.parse(request.responseText) as T & ApiError
      } catch { /* réponse non JSON : message générique ci-dessous */ }
      if (request.status < 300 && payload) resolve(payload)
      else reject(new Error(payload?.error ?? payload?.detail ?? `L’import a échoué (${request.status}).`))
    }
    const body = new FormData()
    body.append('file', file)
    request.send(body)
  })
}

export async function downloadFile(path: string, token: string, filename: string) {
  const response = await fetch(`/api${path}`, { headers: { Authorization: `Bearer ${token}` } })
  if (!response.ok) throw new Error(`Le téléchargement a échoué (${response.status}).`)
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

// ============================================
// Types pour le module Alerting (Module G)
// ============================================

export type AlertSeverity = 'low' | 'medium' | 'high' | 'critical'
export type AlertStatus = 'active' | 'acknowledged' | 'resolved' | 'snoozed'
export type ConditionType = 'threshold' | 'pattern' | 'silence' | 'anomaly'
export type NotificationChannel = 'email' | 'webhook' | 'slack' | 'discord'

export interface AlertCondition {
  type: ConditionType
  field: string
  operator?: '>' | '<' | '>=' | '<=' | '==' | '!=' | 'regex' | 'missing'
  value: any
  time_window?: number
}

export interface NotificationConfig {
  channel: NotificationChannel
  config: Record<string, any>
}

export interface AlertRule {
  id?: string
  name: string
  description?: string
  enabled: boolean
  severity: AlertSeverity
  condition: AlertCondition
  query: Record<string, any>
  notifications: NotificationConfig[]
  cooldown_minutes: number
  last_triggered?: string
  trigger_count?: number
  created_by?: string
  created_at?: string
  updated_at?: string
}

export interface TriggeredAlert {
  id: string
  rule_id: string
  rule_name: string
  severity: AlertSeverity
  status: AlertStatus
  triggered_at: string
  acknowledged_at?: string
  acknowledged_by?: string
  resolved_at?: string
  resolved_by?: string
  snoozed_until?: string
  condition_met: {
    value: any
    threshold: any
    operator: string
    count: number
  }
  affected_logs: LogRow[]
  notifications_sent: Array<{
    channel: string
    sent_at: string
    success: boolean
    error?: string
  }>
  comments: Array<{
    user: string
    text: string
    created_at: string
  }>
}

export interface AlertStats {
  total_rules: number
  active_rules: number
  total_alerts: number
  alerts_24h: number
  alerts_7d: number
  active_alerts: number
  by_severity: Record<AlertSeverity, number>
  by_status: Record<AlertStatus, number>
  top_triggered_rules: Array<{
    rule_name: string
    count: number
  }>
}

export interface AlertTestResult {
  condition_met: boolean
  count: number
  threshold: any
  operator: string
  time_window_minutes: number
  message: string
  sample_logs: LogRow[]
}
