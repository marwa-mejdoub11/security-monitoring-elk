import { useState } from 'react'
import { useLiveSocket } from './useLiveSocket'

interface Metrics {
  logs_per_second: number
  errors_per_minute: number
  logs_last_minute: number
  connected_users: number
  timestamp: string
}

function LiveMetrics({ token }: { token: string }) {
  const [metrics, setMetrics] = useState<Metrics | null>(null)
  const [history, setHistory] = useState<number[]>([])
  const historyMaxLength = 20

  const { connected } = useLiveSocket('/ws/live-metrics/', token, (data) => {
    if (data.type !== 'metrics') return
    setMetrics(data.metrics)
    setHistory(prev => [...prev, data.metrics.logs_per_second].slice(-historyMaxLength))
  })

  function formatRate(rate: number): string {
    if (rate >= 1000) return `${(rate / 1000).toFixed(1)}k`
    return rate.toFixed(1)
  }

  function getSparklineHeight(value: number, max: number): string {
    if (max === 0) return '2%'
    return `${Math.max(2, (value / max) * 100)}%`
  }

  const maxHistory = Math.max(...history, 1)

  return (
    <article className="panel live-metrics-panel">
      <div className="panel-heading">
        <div>
          <h2>Métriques temps réel</h2>
          <p className="muted">Flux en direct via WebSocket</p>
        </div>
        <span className={`live-tag ${connected ? 'connected' : 'disconnected'}`}>
          <i />
          {connected ? 'Connecté' : 'Déconnecté'}
        </span>
      </div>

      {metrics ? (
        <div className="metrics-grid">
          <div className="metric-card">
            <div className="metric-icon logs-icon">📊</div>
            <div className="metric-content">
              <span className="metric-label">Logs/seconde</span>
              <strong className="metric-value">{formatRate(metrics.logs_per_second)}</strong>
              <small className="metric-note">{metrics.logs_last_minute} sur la dernière minute</small>
            </div>
          </div>

          <div className="metric-card">
            <div className="metric-icon errors-icon">❌</div>
            <div className="metric-content">
              <span className="metric-label">Erreurs/minute</span>
              <strong className="metric-value error-value">{metrics.errors_per_minute}</strong>
              <small className="metric-note">
                {metrics.errors_per_minute > 0 
                  ? `${((metrics.errors_per_minute / metrics.logs_last_minute) * 100).toFixed(1)}% taux d'erreur`
                  : 'Aucune erreur détectée'
                }
              </small>
            </div>
          </div>

          <div className="metric-card">
            <div className="metric-icon users-icon">👥</div>
            <div className="metric-content">
              <span className="metric-label">Utilisateurs actifs</span>
              <strong className="metric-value users-value">{metrics.connected_users}</strong>
              <small className="metric-note">Connectés en ce moment</small>
            </div>
          </div>

          <div className="metric-card sparkline-card">
            <div className="metric-content full-width">
              <span className="metric-label">Activité récente</span>
              <div className="sparkline">
                {history.map((value, index) => (
                  <span
                    key={`${metrics.timestamp}-${index}`}
                    className="sparkline-bar"
                    style={{ height: getSparklineHeight(value, maxHistory) }}
                    title={`${value.toFixed(1)} logs/s`}
                  />
                ))}
              </div>
              <small className="metric-note">Logs par seconde (dernières {historyMaxLength} mesures)</small>
            </div>
          </div>
        </div>
      ) : (
        <div className="metrics-loading">
          {connected ? (
            <p>En attente des premières métriques...</p>
          ) : (
            <p>Connexion au serveur de métriques...</p>
          )}
        </div>
      )}
    </article>
  )
}

export default LiveMetrics
