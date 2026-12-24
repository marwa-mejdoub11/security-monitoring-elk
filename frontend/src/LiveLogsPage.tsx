import { useEffect, useRef, useState } from 'react'
import type { LogRow } from './api'
import { useLiveSocket } from './useLiveSocket'

interface LiveLogFilters {
  status?: string
  severity?: string
  source_ip?: string
}

function formatTime(timestamp?: string): string {
  if (!timestamp) return '—'
  const date = new Date(timestamp)
  return date.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit', second: '2-digit', fractionalSecondDigits: 3 })
}

function LiveLogsPage({ token }: { token: string }) {
  const [logs, setLogs] = useState<LogRow[]>([])
  const [error, setError] = useState('')
  const [paused, setPaused] = useState(false)
  const [autoScroll, setAutoScroll] = useState(true)
  const [filters, setFilters] = useState<LiveLogFilters>({})
  const [maxLogs, setMaxLogs] = useState(100)
  const [stats, setStats] = useState({ total: 0, rate: 0 })
  
  const logsEndRef = useRef<HTMLDivElement>(null)
  const logsCountRef = useRef<number>(0)

  const { connected, send } = useLiveSocket('/ws/live-logs/', token, handleMessage)

  // Calculer le débit toutes les secondes
  useEffect(() => {
    const rateInterval = setInterval(() => {
      setStats(prev => ({ ...prev, rate: logsCountRef.current }))
      logsCountRef.current = 0
    }, 1000)
    return () => clearInterval(rateInterval)
  }, [])

  useEffect(() => {
    if (autoScroll && logsEndRef.current) {
      logsEndRef.current.scrollIntoView({ behavior: 'smooth' })
    }
  }, [logs, autoScroll])

  function handleMessage(data: any) {
    switch (data.type) {
      case 'connection':
        // Première connexion ou reconnexion : renvoyer les filtres, puis charger l'historique
        applyFilters(filters)
        break
      case 'new_logs':
        if (!paused) handleNewLogs(data.logs)
        break
      case 'recent_logs':
        setLogs([...data.logs].reverse().slice(-maxLogs)) // Plus récent en bas
        setStats(prev => ({ ...prev, total: data.count }))
        break
      case 'filters_updated':
        setError('')
        break
      case 'error':
        setError(data.message)
        break
    }
  }

  function handleNewLogs(newLogs: LogRow[]) {
    logsCountRef.current += newLogs.length
    // Buffer circulaire : on garde seulement les maxLogs derniers
    setLogs(prev => [...prev, ...newLogs].slice(-maxLogs))
    setStats(prev => ({ ...prev, total: prev.total + newLogs.length }))
  }

  function applyFilters(nextFilters: LiveLogFilters) {
    send({ action: 'set_filters', filters: nextFilters })
    send({ action: 'get_recent', limit: maxLogs })
  }

  function changeFilter(change: LiveLogFilters) {
    const nextFilters = { ...filters, ...change }
    setFilters(nextFilters)
    applyFilters(nextFilters)
  }

  function togglePause() {
    if (paused) send({ action: 'get_recent', limit: maxLogs }) // Rattraper les logs manqués
    setPaused(!paused)
  }

  function clearLogs() {
    setLogs([])
    setStats({ total: 0, rate: 0 })
    logsCountRef.current = 0
  }

  function exportLogs() {
    const csv = [
      ['Timestamp', 'Status', 'Severity', 'Source IP', 'Username', 'Message'].join(','),
      ...logs.map(log => [
        log['@timestamp'] || '',
        log.status || '',
        log.severity || '',
        log.source_ip || '',
        log.username || '',
        `"${(log.message || '').replace(/"/g, '""')}"` // Escape quotes
      ].join(','))
    ].join('\n')
    
    const blob = new Blob([csv], { type: 'text/csv' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `live-logs-${new Date().toISOString()}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  function getStatusColor(status?: string): string {
    if (status === 'failed') return '#ef4444'
    if (status === 'success') return '#10b981'
    return '#6b7280'
  }

  function getSeverityColor(severity?: string): string {
    switch (severity?.toLowerCase()) {
      case 'critical': return '#dc2626'
      case 'high': return '#ea580c'
      case 'medium': return '#f59e0b'
      case 'low': return '#3b82f6'
      default: return '#6b7280'
    }
  }

  return (
    <>
      <section className="page-intro page-intro-actions">
        <div>
          <p className="eyebrow">STREAMING TEMPS RÉEL</p>
          <h1>Live Logs</h1>
          <p className="muted">Flux de logs en direct avec WebSocket</p>
        </div>
        <div className="connection-indicator">
          <span className={`status-dot ${connected ? 'connected' : 'disconnected'}`} />
          <span>{connected ? 'Connecté' : 'Déconnecté'}</span>
        </div>
      </section>

      {error && <p className="form-error notice" role="alert">{error}</p>}

      <section className="live-stats-bar">
        <div className="live-stat">
          <span className="live-stat-label">Logs affichés</span>
          <strong>{logs.length}</strong>
        </div>
        <div className="live-stat">
          <span className="live-stat-label">Rate actuel</span>
          <strong>{stats.rate} <small>logs/s</small></strong>
        </div>
        <div className="live-stat">
          <span className="live-stat-label">Total session</span>
          <strong>{stats.total}</strong>
        </div>
        <div className="live-stat">
          <span className="live-stat-label">Buffer max</span>
          <strong>{maxLogs}</strong>
        </div>
      </section>

      <section className="panel live-controls-panel">
        <div className="live-controls">
          <div className="control-group">
            <button
              className={`button ${paused ? 'primary' : 'secondary'}`}
              onClick={togglePause}
              type="button"
            >
              {paused ? '▶️ Reprendre' : '⏸️ Pause'}
            </button>
            <button
              className="button secondary"
              onClick={clearLogs}
              type="button"
            >
              🗑️ Vider
            </button>
            <button
              className="button secondary"
              onClick={exportLogs}
              type="button"
            >
              💾 Exporter CSV
            </button>
          </div>

          <div className="control-group">
            <label className="checkbox-label">
              <input
                checked={autoScroll}
                onChange={(e) => setAutoScroll(e.target.checked)}
                type="checkbox"
              />
              <span>Auto-scroll</span>
            </label>
            <label className="select-label">
              <span>Buffer:</span>
              <select
                onChange={(e) => setMaxLogs(Number.parseInt(e.target.value))}
                value={maxLogs}
              >
                <option value="50">50 logs</option>
                <option value="100">100 logs</option>
                <option value="200">200 logs</option>
                <option value="500">500 logs</option>
              </select>
            </label>
          </div>
        </div>

        <div className="live-filters">
          <input
            className="filter-input"
            onChange={(e) => setFilters({ ...filters, source_ip: e.target.value })}
            onKeyDown={(e) => e.key === 'Enter' && applyFilters(filters)}
            placeholder="Filtrer par IP..."
            type="text"
            value={filters.source_ip || ''}
          />
          <select
            className="filter-select"
            onChange={(e) => changeFilter({ status: e.target.value })}
            value={filters.status || ''}
          >
            <option value="">Tous les statuts</option>
            <option value="success">Success</option>
            <option value="failed">Failed</option>
          </select>
          <select
            className="filter-select"
            onChange={(e) => changeFilter({ severity: e.target.value })}
            value={filters.severity || ''}
          >
            <option value="">Toutes gravités</option>
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
            <option value="critical">Critical</option>
          </select>
          <button
            className="button primary small"
            onClick={() => applyFilters(filters)}
            type="button"
          >
            🔍 Appliquer
          </button>
        </div>
      </section>

      <section className="panel live-logs-panel">
        <div className="live-logs-container">
          {logs.length === 0 ? (
            <div className="empty-state">
              {paused ? (
                <p>⏸️ Flux en pause. Cliquez sur "Reprendre" pour continuer.</p>
              ) : (
                <p>En attente de nouveaux logs...</p>
              )}
            </div>
          ) : (
            <div className="live-logs-list">
              {logs.map((log, index) => (
                <div
                  key={log.id || `${log['@timestamp']}-${index}`}
                  className="live-log-row"
                  style={{
                    borderLeftColor: log.status === 'failed' 
                      ? '#ef4444' 
                      : log.status === 'success' 
                        ? '#10b981' 
                        : '#6b7280'
                  }}
                >
                  <div className="live-log-time">
                    {formatTime(log['@timestamp'])}
                  </div>
                  <div className="live-log-badges">
                    <span
                      className="live-badge"
                      style={{ backgroundColor: getStatusColor(log.status) }}
                    >
                      {log.status || '—'}
                    </span>
                    {log.severity && (
                      <span
                        className="live-badge"
                        style={{ backgroundColor: getSeverityColor(log.severity) }}
                      >
                        {log.severity}
                      </span>
                    )}
                  </div>
                  <div className="live-log-ip">
                    {log.source_ip || '—'}
                  </div>
                  <div className="live-log-user">
                    {log.username || '—'}
                  </div>
                  <div className="live-log-message">
                    {log.message || log.event_type || '—'}
                  </div>
                </div>
              ))}
              <div ref={logsEndRef} />
            </div>
          )}
        </div>
      </section>

      {paused && (
        <div className="paused-overlay">
          <div className="paused-message">
            <span>⏸️</span>
            <p>Flux en pause</p>
            <button
              className="button primary"
              onClick={togglePause}
              type="button"
            >
              Reprendre
            </button>
          </div>
        </div>
      )}
    </>
  )
}

export default LiveLogsPage
