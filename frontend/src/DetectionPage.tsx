import type { ChartConfiguration } from 'chart.js'
import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { apiRequest, type Role } from './api'
import ChartCanvas from './ChartCanvas'
import { errorText, formatDate, formatNumber } from './format'

interface Score {
  ip: string
  score: number
  reasons: string[]
  attempts: number
  failures: number
  accounts: number
  countries: string[]
  last_seen: string
  blocked: boolean
}

interface Quality {
  found: number
  attacks: number
  false_alarms: number
  recall: number
}

interface MlSettings {
  threshold: number
  recommended: number
  alerts: boolean
}

interface DetectionData {
  model: {
    training_size: number
    test_size: number
    test_days: number
    model: Quality
    rule: Quality
    by_attack: Record<string, { total: number; model: number; rule: number }>
  } | null
  detection: {
    computed_at: string
    ip_count: number
    event_count: number
    history_logins: number
    scores: Score[]
    timeline: Array<{ date: string; usual: number; suspicious: number }>
  } | null
  settings: MlSettings
}

const ATTACKS: Record<string, string> = {
  brute_force: 'Force brute rapide',
  slow_brute_force: 'Force brute lente',
  password_spraying: 'Un mot de passe testé sur beaucoup de comptes',
  stolen_password: 'Compte volé',
}
const BLUE = '#2a78d6'
const RED = '#e34948'
const MIN_HISTORY = 200

function timelineConfig(timeline: Array<{ date: string; usual: number; suspicious: number }>): ChartConfiguration<'bar'> {
  const series = (label: string, color: string, data: number[]) => ({
    label, data, backgroundColor: color, borderColor: '#fff', borderWidth: { top: 2 }, borderRadius: 3, maxBarThickness: 26,
  })
  return {
    type: 'bar',
    data: {
      labels: timeline.map((item) => `${new Date(item.date).getHours()} h`),
      datasets: [
        series('IP habituelles', BLUE, timeline.map((item) => item.usual)),
        series('IP suspectes', RED, timeline.map((item) => item.suspicious)),
      ],
    },
    options: {
      animation: false,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: { legend: { align: 'start', labels: { boxWidth: 12, boxHeight: 12 } } },
      scales: {
        x: { stacked: true, grid: { display: false }, ticks: { maxRotation: 0 } },
        y: { stacked: true, beginAtZero: true, border: { display: false }, grid: { color: '#edf0f5' }, ticks: { precision: 0 } },
      },
    },
  }
}

function DetectionPage({ token, role, onShowLogs }: { token: string; role: Role; onShowLogs: (ip: string) => void }) {
  const [data, setData] = useState<DetectionData | null>(null)
  const [form, setForm] = useState<{ threshold: number; alerts: boolean } | null>(null)
  const [showAll, setShowAll] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const canBlock = role === 'admin' || role === 'analyste'

  const load = useCallback(() => {
    apiRequest<DetectionData>('/ml/detection', token)
      .then(setData)
      .catch((loadError: unknown) => setError(errorText(loadError)))
  }, [token])

  useEffect(() => {
    load()
    const timer = setInterval(load, 30000)
    return () => clearInterval(timer)
  }, [load])

  const detection = data?.detection
  const chart = useMemo(() => (detection ? timelineConfig(detection.timeline) : null), [detection])
  const threshold = data?.settings.threshold ?? 0
  const suspicious = detection?.scores.filter((item) => item.score >= threshold) ?? []
  const rows = showAll ? detection?.scores ?? [] : suspicious
  const settings = form ?? data?.settings

  async function send(path: string, method: string, body: object, success: string) {
    setMessage('')
    setError('')
    try {
      await apiRequest(path, token, { method, body: JSON.stringify(body) })
      setMessage(success)
      load()
      return true
    } catch (sendError) {
      setError(errorText(sendError))
      return false
    }
  }

  async function saveSettings(event: FormEvent) {
    event.preventDefault()
    if (!settings) return
    const saved = await send('/ml/settings', 'PUT', { threshold: settings.threshold, alerts: settings.alerts },
      'Réglages enregistrés, appliqués à la prochaine analyse.')
    if (saved) setForm(null)
  }

  return (
    <>
      <section className="page-intro">
        <p className="eyebrow">MACHINE LEARNING</p>
        <h1>Détection IA</h1>
        <p className="muted">Le modèle compare chaque IP au trafic habituel et repère ce que la règle des 5 échecs ne voit pas. Analyse chaque minute, sur 24 heures.</p>
      </section>
      {message && <p className="form-success notice" role="status">{message}</p>}
      {error && <p className="form-error notice" role="alert">{error}</p>}
      {data && !detection && <div className="empty-state">Le modèle s’entraîne. Premier résultat dans une minute environ.</div>}

      {data && detection && chart && (
        <>
          <section aria-label="Résumé de l’analyse" className="stat-grid">
            {[
              { label: 'IP suspectes', value: suspicious.length, note: `Score de ${threshold} ou plus`, tone: 'red' },
              { label: 'IP analysées', value: detection.ip_count, note: 'Actives depuis 24 heures', tone: 'blue' },
              { label: 'Connexions analysées', value: detection.event_count, note: `Calculé le ${formatDate(detection.computed_at)}`, tone: 'violet' },
              { label: 'Historique appris', value: detection.history_logins, note: 'Connexions réussies des 14 jours précédents', tone: 'green' },
            ].map((card) => (
              <article className={`stat-card ${card.tone}`} key={card.label}>
                <div className="stat-topline"><span>{card.label}</span><span className="stat-dot" /></div>
                <strong>{formatNumber(card.value)}</strong>
                <small>{card.note}</small>
              </article>
            ))}
          </section>
          {detection.history_logins < MIN_HISTORY && (
            <p className="ml-warning" role="note">Peu d’historique : le modèle connaît mal les habitudes de vos utilisateurs, ses scores sont moins fiables.</p>
          )}

          <section className="panel chart-panel">
            <h2>Activité des dernières 24 heures</h2>
            <ChartCanvas config={chart} label="Tentatives par heure, IP habituelles et IP suspectes" />
          </section>

          <section className="panel security-panel">
            <div className="panel-heading">
              <div><h2>{showAll ? 'IP les plus actives par score' : `IP suspectes (${suspicious.length})`}</h2><p className="muted">Un score élevé signifie « inhabituel », pas forcément « attaque ». L’analyste vérifie, puis décide.</p></div>
              <label className="checkbox-label"><input checked={showAll} onChange={(event) => setShowAll(event.target.checked)} type="checkbox" /><span>Voir aussi les IP habituelles</span></label>
            </div>
            {rows.length ? (
              <div className="table-scroll"><table>
                <thead><tr><th>Adresse IP</th><th>Score</th><th>Pourquoi</th><th>Activité</th><th>Règle des 5 échecs</th><th>Actions</th></tr></thead>
                <tbody>{rows.map((item) => (
                  <tr key={item.ip}>
                    <td className="mono">{item.ip}<br /><span className="muted">{item.countries.join(', ')}</span></td>
                    <td><span className="score-cell"><strong>{item.score}</strong><span className="score-track"><span className={item.score >= threshold ? 'high' : ''} style={{ width: `${item.score}%` }} /></span></span></td>
                    <td>{item.reasons.length ? <ul className="reason-list">{item.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul> : <span className="muted">Comportement habituel</span>}</td>
                    <td className="nowrap">{item.attempts} tentative(s)<br />{item.failures} échec(s), {item.accounts} compte(s)</td>
                    <td>{item.blocked ? <span className="status-pill failed">IP bloquée</span> : <span className="muted">Non bloquée</span>}</td>
                    <td><span className="button-group">
                      <button className="button secondary small" onClick={() => onShowLogs(item.ip)} type="button">Voir les logs</button>
                      {canBlock && !item.blocked && <button className="button secondary small" onClick={() => void send('/security/blocked', 'POST', { ip: item.ip, reason: `Détection IA, score ${item.score}` }, `${item.ip} bloquée.`)} type="button">Bloquer</button>}
                    </span></td>
                  </tr>
                ))}</tbody>
              </table></div>
            ) : <div className="empty-state compact">Aucune IP suspecte depuis 24 heures.</div>}
          </section>
        </>
      )}

      {data?.model && (
        <section className="panel security-panel">
          <h2>Le modèle est-il meilleur que la règle ?</h2>
          <p className="muted">Test sur {formatNumber(data.model.test_days)} journées d’entreprises simulées, jamais vues pendant l’entraînement. Avec de vraies données, les résultats seraient probablement moins bons.</p>
          <div className="table-scroll"><table>
            <thead><tr><th>Attaques trouvées</th><th>Règle des 5 échecs</th><th>Modèle</th></tr></thead>
            <tbody>
              {Object.entries(data.model.by_attack).map(([name, row]) => (
                <tr key={name}><td>{ATTACKS[name] ?? name}</td><td>{row.rule} / {row.total}</td><td>{row.model} / {row.total}</td></tr>
              ))}
              <tr className="total-row"><td>Total</td><td>{data.model.rule.recall} %</td><td>{data.model.model.recall} %</td></tr>
              <tr className="total-row"><td>Fausses alertes par semaine</td>
                {[data.model.rule, data.model.model].map((row, index) => <td key={index}>{(7 * row.false_alarms / (data.model?.test_days ?? 1)).toLocaleString('fr-FR', { maximumFractionDigits: 1 })}</td>)}
              </tr>
            </tbody>
          </table></div>
        </section>
      )}

      {settings && (
        <form className="panel security-panel" onSubmit={(event) => void saveSettings(event)}>
          <h2>Réglages</h2>
          <fieldset className="security-fields" disabled={role !== 'admin'}>
            <div className="filters-grid">
              <label>Seuil d’alerte (conseillé : {data?.settings.recommended})
                <input max="100" min="30" onChange={(event) => setForm({ threshold: Number(event.target.value), alerts: settings.alerts })} required type="number" value={settings.threshold} />
              </label>
              <label className="checkbox-label ml-alerts"><input checked={settings.alerts} onChange={(event) => setForm({ threshold: settings.threshold, alerts: event.target.checked })} type="checkbox" /><span>Créer une alerte pour chaque IP suspecte</span></label>
            </div>
            <p className="muted">Seuil plus bas : plus d’attaques trouvées, mais plus de fausses alertes. Le modèle ne bloque jamais une IP tout seul.</p>
          </fieldset>
          {role === 'admin' ? <button className="button primary" type="submit">Enregistrer</button> : <p className="muted">Seul un administrateur peut modifier ces réglages.</p>}
        </form>
      )}
    </>
  )
}

export default DetectionPage
