import { useEffect, useState } from 'react'
import { apiRequest, type AlertRule, type TriggeredAlert, type AlertStats, type AlertSeverity, type AlertStatus, type Role } from './api'

type AlertsView = 'rules' | 'triggered' | 'create' | 'edit'

const severityColors: Record<AlertSeverity, string> = {
  low: '#3498db',
  medium: '#f39c12',
  high: '#e74c3c',
  critical: '#c0392b'
}

const severityIcons: Record<AlertSeverity, string> = {
  low: 'ℹ️',
  medium: '⚠️',
  high: '🔥',
  critical: '🚨'
}

const statusLabels: Record<AlertStatus, string> = {
  active: 'Active',
  acknowledged: 'Vue',
  resolved: 'Résolue',
  snoozed: 'En pause'
}

function formatRelativeTime(dateString: string): string {
  const date = new Date(dateString)
  const now = new Date()
  const diff = now.getTime() - date.getTime()
  const minutes = Math.floor(diff / 60000)
  const hours = Math.floor(minutes / 60)
  const days = Math.floor(hours / 24)
  
  if (days > 0) return `Il y a ${days}j`
  if (hours > 0) return `Il y a ${hours}h`
  if (minutes > 0) return `Il y a ${minutes}min`
  return 'À l\'instant'
}

function AlertsPage({ token, role }: { token: string; role: Role }) {
  const isAdmin = role === 'admin' // seul l'admin modifie les règles, l'analyste traite les alertes
  const [view, setView] = useState<AlertsView>('rules')
  const [rules, setRules] = useState<AlertRule[]>([])
  const [triggeredAlerts, setTriggeredAlerts] = useState<TriggeredAlert[]>([])
  const [stats, setStats] = useState<AlertStats | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [selectedRule, setSelectedRule] = useState<AlertRule | null>(null)

  useEffect(() => {
    void loadStats()
    if (view === 'rules') void loadRules()
    if (view === 'triggered') void loadTriggeredAlerts()
  }, [view])

  async function loadStats() {
    try {
      const data = await apiRequest<AlertStats>('/alerts/statistics', token)
      setStats(data)
    } catch (err) {
      console.error('Erreur chargement stats:', err)
    }
  }

  async function loadRules() {
    setLoading(true)
    setError('')
    try {
      const data = await apiRequest<{ total: number; rules: AlertRule[] }>('/alerts/rules/list', token)
      setRules(data.rules)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur chargement règles')
    } finally {
      setLoading(false)
    }
  }

  async function loadTriggeredAlerts() {
    setLoading(true)
    setError('')
    try {
      const data = await apiRequest<{ total: number; active_count: number; alerts: TriggeredAlert[] }>(
        '/alerts/triggered',
        token
      )
      setTriggeredAlerts(data.alerts)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur chargement alertes')
    } finally {
      setLoading(false)
    }
  }

  async function toggleRuleEnabled(ruleId: string, enabled: boolean) {
    try {
      await apiRequest(`/alerts/rules/${ruleId}/update`, token, {
        method: 'PATCH',
        body: JSON.stringify({ enabled })
      })
      void loadRules()
      void loadStats()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur mise à jour règle')
    }
  }

  async function deleteRule(ruleId: string) {
    if (!confirm('Supprimer cette règle d\'alerte ?')) return
    try {
      await apiRequest(`/alerts/rules/${ruleId}/delete`, token, { method: 'DELETE' })
      void loadRules()
      void loadStats()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur suppression règle')
    }
  }

  async function acknowledgeAlert(alertId: string) {
    try {
      await apiRequest(`/alerts/triggered/${alertId}/acknowledge`, token, { method: 'POST' })
      void loadTriggeredAlerts()
      void loadStats()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur')
    }
  }

  async function resolveAlert(alertId: string) {
    try {
      await apiRequest(`/alerts/triggered/${alertId}/resolve`, token, { method: 'POST' })
      void loadTriggeredAlerts()
      void loadStats()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur')
    }
  }

  return (
    <>
      <section className="page-intro page-intro-actions">
        <div>
          <p className="eyebrow">SYSTÈME D'ALERTING</p>
          <h1>Gestion des alertes</h1>
          <p className="muted">Configurez des règles et suivez les alertes déclenchées en temps réel.</p>
        </div>
        {isAdmin && (
          <button
            className="button primary"
            onClick={() => { setView('create'); setSelectedRule(null) }}
            type="button"
          >
            + Nouvelle règle
          </button>
        )}
      </section>

      {stats && (
        <section className="stat-grid alerts-stat-grid">
          <article className="stat-card blue">
            <div className="stat-topline"><span>Règles actives</span><span className="stat-dot" /></div>
            <strong>{stats.active_rules}/{stats.total_rules}</strong>
            <small>Règles d'alerte</small>
          </article>
          <article className="stat-card red">
            <div className="stat-topline"><span>Alertes actives</span><span className="stat-dot" /></div>
            <strong>{stats.active_alerts}</strong>
            <small>En attente de traitement</small>
          </article>
          <article className="stat-card orange">
            <div className="stat-topline"><span>Dernières 24h</span><span className="stat-dot" /></div>
            <strong>{stats.alerts_24h}</strong>
            <small>Alertes déclenchées</small>
          </article>
          <article className="stat-card violet">
            <div className="stat-topline"><span>Derniers 7 jours</span><span className="stat-dot" /></div>
            <strong>{stats.alerts_7d}</strong>
            <small>Alertes au total</small>
          </article>
        </section>
      )}

      <nav className="tab-nav">
        <button
          className={view === 'rules' ? 'active' : ''}
          onClick={() => setView('rules')}
          type="button"
        >
          📋 Règles d'alerte
        </button>
        <button
          className={view === 'triggered' ? 'active' : ''}
          onClick={() => setView('triggered')}
          type="button"
        >
          🚨 Alertes déclenchées {stats?.active_alerts ? `(${stats.active_alerts})` : ''}
        </button>
      </nav>

      {error && <p className="form-error notice" role="alert">{error}</p>}

      {view === 'rules' && (
        <section className="panel">
          <div className="panel-heading">
            <div>
              <h2>Règles d'alerte</h2>
              <p className="muted">{rules.length} règle(s) configurée(s){isAdmin ? '' : ' par l’administrateur'}</p>
            </div>
          </div>
          
          {loading ? (
            <div className="empty-state">Chargement...</div>
          ) : rules.length === 0 ? (
            <div className="empty-state">
              <p>Aucune règle d'alerte configurée.</p>
              {isAdmin && (
                <button className="button primary" onClick={() => setView('create')} type="button">
                  Créer la première règle
                </button>
              )}
            </div>
          ) : (
            <div className="alerts-list">
              {rules.map(rule => (
                <article key={rule.id} className="alert-rule-card">
                  <div className="alert-rule-header">
                    <div className="alert-rule-title">
                      <span className="severity-badge" style={{ backgroundColor: severityColors[rule.severity] }}>
                        {severityIcons[rule.severity]} {rule.severity.toUpperCase()}
                      </span>
                      <strong>{rule.name}</strong>
                      {!rule.enabled && <span className="status-pill">Désactivée</span>}
                    </div>
                    {isAdmin && <div className="alert-rule-actions">
                      <button
                        className="icon-button"
                        onClick={() => toggleRuleEnabled(rule.id!, !rule.enabled)}
                        title={rule.enabled ? 'Désactiver' : 'Activer'}
                        type="button"
                      >
                        {rule.enabled ? '⏸' : '▶'}
                      </button>
                      <button
                        className="icon-button"
                        onClick={() => { setSelectedRule(rule); setView('edit') }}
                        title="Modifier"
                        type="button"
                      >
                        ✏️
                      </button>
                      <button
                        className="icon-button"
                        onClick={() => void deleteRule(rule.id!)}
                        title="Supprimer"
                        type="button"
                      >
                        🗑️
                      </button>
                    </div>}
                  </div>
                  
                  <p className="alert-rule-description">{rule.description || 'Aucune description'}</p>
                  
                  <div className="alert-rule-details">
                    <div>
                      <span className="label">Condition :</span>
                      <code>
                        {rule.condition.field} {rule.condition.operator} {JSON.stringify(rule.condition.value)}
                      </code>
                      <span className="muted"> (fenêtre : {rule.condition.time_window || 15} min)</span>
                    </div>
                    <div>
                      <span className="label">Cooldown :</span> {rule.cooldown_minutes} minutes
                    </div>
                    <div>
                      <span className="label">Notifications :</span> {rule.notifications.length} canal(aux)
                    </div>
                  </div>
                  
                  {rule.last_triggered && (
                    <div className="alert-rule-footer">
                      <span className="muted">
                        Dernière alerte : {formatRelativeTime(rule.last_triggered)} ({rule.trigger_count} fois)
                      </span>
                    </div>
                  )}
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {view === 'triggered' && (
        <section className="panel">
          <div className="panel-heading">
            <div>
              <h2>Alertes déclenchées</h2>
              <p className="muted">{triggeredAlerts.length} alerte(s) récente(s)</p>
            </div>
          </div>
          
          {loading ? (
            <div className="empty-state">Chargement...</div>
          ) : triggeredAlerts.length === 0 ? (
            <div className="empty-state">Aucune alerte déclenchée pour le moment.</div>
          ) : (
            <div className="alerts-list">
              {triggeredAlerts.map(alert => (
                <article key={alert.id} className={`triggered-alert-card ${alert.status}`}>
                  <div className="triggered-alert-header">
                    <div>
                      <span className="severity-badge" style={{ backgroundColor: severityColors[alert.severity] }}>
                        {severityIcons[alert.severity]} {alert.severity.toUpperCase()}
                      </span>
                      <strong>{alert.rule_name}</strong>
                    </div>
                    <span className={`status-pill ${alert.status}`}>
                      {statusLabels[alert.status]}
                    </span>
                  </div>
                  
                  <p className="triggered-alert-time">
                    Déclenchée {formatRelativeTime(alert.triggered_at)}
                  </p>
                  
                  <div className="triggered-alert-condition">
                    <span className="label">Condition remplie :</span>
                    <code>
                      {alert.condition_met.count} {alert.condition_met.operator} {alert.condition_met.threshold}
                    </code>
                  </div>
                  
                  <div className="triggered-alert-logs">
                    <details>
                      <summary>{alert.affected_logs.length} événement(s) affecté(s)</summary>
                      <div className="log-samples">
                        {alert.affected_logs.slice(0, 3).map((log, idx) => (
                          <div key={idx} className="log-sample">
                            <span className="log-time">{log['@timestamp']}</span>
                            <span className="log-message">{log.message || log.event_type}</span>
                          </div>
                        ))}
                      </div>
                    </details>
                  </div>
                  
                  {alert.status === 'active' && (
                    <div className="triggered-alert-actions">
                      <button
                        className="button secondary small"
                        onClick={() => void acknowledgeAlert(alert.id)}
                        type="button"
                      >
                        ✓ Marquer comme vue
                      </button>
                      <button
                        className="button primary small"
                        onClick={() => void resolveAlert(alert.id)}
                        type="button"
                      >
                        ✓ Résoudre
                      </button>
                    </div>
                  )}
                  
                  {alert.acknowledged_by && (
                    <p className="triggered-alert-ack">
                      Vue par {alert.acknowledged_by} {formatRelativeTime(alert.acknowledged_at!)}
                    </p>
                  )}
                  
                  {alert.resolved_by && (
                    <p className="triggered-alert-resolved">
                      ✓ Résolue par {alert.resolved_by} {formatRelativeTime(alert.resolved_at!)}
                    </p>
                  )}
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {(view === 'create' || view === 'edit') && (
        <AlertRuleForm
          token={token}
          rule={selectedRule}
          onSave={() => { setView('rules'); void loadRules(); void loadStats() }}
          onCancel={() => setView('rules')}
        />
      )}
    </>
  )
}

function AlertRuleForm({
  token,
  rule,
  onSave,
  onCancel
}: {
  token: string
  rule: AlertRule | null
  onSave: () => void
  onCancel: () => void
}) {
  const [formData, setFormData] = useState<Partial<AlertRule>>(
    rule || {
      name: '',
      description: '',
      enabled: true,
      severity: 'medium',
      condition: {
        type: 'threshold',
        field: 'status',
        operator: '>',
        value: 10,
        time_window: 15
      },
      query: {
        match: { status: 'failed' }
      },
      notifications: [],
      cooldown_minutes: 15
    }
  )
  const [emails, setEmails] = useState<string>(
    (rule?.notifications ?? [])
      .filter((notification) => notification.channel === 'email')
      .flatMap((notification) => notification.config.to_emails ?? [])
      .join(', ')
  )
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<any>(null)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  async function handleTest() {
    setTesting(true)
    setTestResult(null)
    setError('')
    try {
      const result = await apiRequest('/alerts/test', token, {
        method: 'POST',
        body: JSON.stringify({
          query: formData.query,
          condition: formData.condition
        })
      })
      setTestResult(result)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur lors du test')
    } finally {
      setTesting(false)
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError('')
    const recipients = emails.split(',').map((email) => email.trim()).filter(Boolean)
    const payload = {
      ...formData,
      notifications: [
        ...(formData.notifications ?? []).filter((notification) => notification.channel !== 'email'),
        ...(recipients.length ? [{ channel: 'email', config: { to_emails: recipients } }] : [])
      ]
    }
    
    try {
      if (rule?.id) {
        await apiRequest(`/alerts/rules/${rule.id}/update`, token, {
          method: 'PUT',
          body: JSON.stringify(payload)
        })
      } else {
        await apiRequest('/alerts/rules', token, {
          method: 'POST',
          body: JSON.stringify(payload)
        })
      }
      onSave()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur lors de la sauvegarde')
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="panel">
      <div className="panel-heading">
        <h2>{rule ? 'Modifier' : 'Créer'} une règle d'alerte</h2>
      </div>
      
      <form className="stack-form alert-rule-form" onSubmit={handleSubmit}>
        <label>
          Nom de la règle *
          <input
            onChange={(e) => setFormData({ ...formData, name: e.target.value })}
            required
            type="text"
            value={formData.name}
          />
        </label>

        <label>
          Description
          <textarea
            onChange={(e) => setFormData({ ...formData, description: e.target.value })}
            rows={2}
            value={formData.description}
          />
        </label>

        <div className="form-row">
          <label>
            Gravité *
            <select
              onChange={(e) => setFormData({ ...formData, severity: e.target.value as AlertSeverity })}
              required
              value={formData.severity}
            >
              <option value="low">🔵 Low</option>
              <option value="medium">🟡 Medium</option>
              <option value="high">🟠 High</option>
              <option value="critical">🔴 Critical</option>
            </select>
          </label>

          <label>
            Cooldown (minutes) *
            <input
              min="0"
              onChange={(e) => setFormData({ ...formData, cooldown_minutes: Number.parseInt(e.target.value) })}
              required
              type="number"
              value={formData.cooldown_minutes}
            />
          </label>
        </div>

        <fieldset className="form-fieldset">
          <legend>Condition de déclenchement</legend>
          
          <div className="form-row">
            <label>
              Champ Elasticsearch *
              <input
                onChange={(e) => setFormData({
                  ...formData,
                  condition: { ...formData.condition!, field: e.target.value }
                })}
                placeholder="status, severity, source_ip..."
                required
                type="text"
                value={formData.condition?.field}
              />
            </label>

            <label>
              Opérateur *
              <select
                onChange={(e) => setFormData({
                  ...formData,
                  condition: { ...formData.condition!, operator: e.target.value as any }
                })}
                required
                value={formData.condition?.operator}
              >
                <option value=">">{'>'} supérieur</option>
                <option value=">=">{'>='} supérieur ou égal</option>
                <option value="<">{'<'} inférieur</option>
                <option value="<=">{'<='} inférieur ou égal</option>
                <option value="==">== égal</option>
                <option value="!=">!= différent</option>
              </select>
            </label>
          </div>

          <div className="form-row">
            <label>
              Valeur seuil *
              <input
                onChange={(e) => setFormData({
                  ...formData,
                  condition: { ...formData.condition!, value: Number.parseInt(e.target.value) || e.target.value }
                })}
                placeholder="10"
                required
                type="text"
                value={formData.condition?.value}
              />
            </label>

            <label>
              Fenêtre temporelle (minutes) *
              <input
                min="1"
                onChange={(e) => setFormData({
                  ...formData,
                  condition: { ...formData.condition!, time_window: Number.parseInt(e.target.value) }
                })}
                required
                type="number"
                value={formData.condition?.time_window}
              />
            </label>
          </div>
        </fieldset>

        <label>
          Requête Elasticsearch (JSON) *
          <textarea
            onChange={(e) => {
              try {
                setFormData({ ...formData, query: JSON.parse(e.target.value) })
              } catch {
                // Invalid JSON, keep typing
              }
            }}
            placeholder='{"match": {"status": "failed"}}'
            required
            rows={4}
            defaultValue={JSON.stringify(formData.query, null, 2)}
          />
          <small className="muted">Format Query DSL - Ex: {`{"match": {"status": "failed"}}`}</small>
        </label>

        <label>
          Emails à notifier (séparés par des virgules)
          <input
            onChange={(e) => setEmails(e.target.value)}
            placeholder="soc@exemple.tn"
            type="text"
            value={emails}
          />
        </label>

        <div className="form-actions">
          <button
            className="button secondary"
            disabled={testing}
            onClick={handleTest}
            type="button"
          >
            {testing ? 'Test en cours...' : '🧪 Tester la règle'}
          </button>
          <button className="button secondary" onClick={onCancel} type="button">
            Annuler
          </button>
          <button className="button primary" disabled={saving} type="submit">
            {saving ? 'Enregistrement...' : '💾 Enregistrer'}
          </button>
        </div>

        {error && <p className="form-error" role="alert">{error}</p>}
        
        {testResult && (
          <div className={`test-result ${testResult.condition_met ? 'success' : 'info'}`}>
            <strong>{testResult.message}</strong>
            <p>
              {testResult.count} événements trouvés sur les {testResult.time_window_minutes} dernières minutes.
            </p>
            {testResult.sample_logs.length > 0 && (
              <details>
                <summary>Logs exemples ({testResult.sample_logs.length})</summary>
                <pre>{JSON.stringify(testResult.sample_logs, null, 2)}</pre>
              </details>
            )}
          </div>
        )}
      </form>
    </section>
  )
}

export default AlertsPage
