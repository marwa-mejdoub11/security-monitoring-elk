import type { ChartConfiguration } from 'chart.js'
import { useEffect, useMemo, useState } from 'react'
import { apiRequest, type Stats } from './api'
import ChartCanvas from './ChartCanvas'
import { errorText, formatNumber } from './format'
import LiveMetrics from './LiveMetrics'

type Target = 'search' | 'upload' | 'files'

const PERIODS = [['24h', '24 heures'], ['7d', '7 jours'], ['30d', '30 jours']]
const SEVERITIES = ['critical', 'high', 'medium', 'low']
const BLUE = '#2a78d6'
const RED = '#e34948'
const REFRESH_MS = 30000

function bucketLabel(date: string, period: string) {
  // La date contient déjà l'heure locale : on la lit telle quelle, sans conversion
  const [day, time] = date.split('T')
  return period === '24h' ? `${time.slice(0, 2)} h` : day.slice(5).split('-').reverse().join('/')
}

function activityConfig(stats: Stats, period: string): ChartConfiguration<'bar'> {
  const series = (label: string, color: string, data: number[]) => ({
    label, data, backgroundColor: color, borderColor: '#fff', borderWidth: { top: 2 }, borderRadius: 3, maxBarThickness: 26,
  })
  return {
    type: 'bar',
    data: {
      labels: stats.activity.map((item) => bucketLabel(item.date, period)),
      datasets: [
        series('Réussies', BLUE, stats.activity.map((item) => item.success)),
        series('Échouées', RED, stats.activity.map((item) => item.failed)),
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

function rankingConfig(entries: Array<[string, number]>): ChartConfiguration<'bar'> {
  return {
    type: 'bar',
    data: {
      labels: entries.map(([name, count]) => `${name} (${formatNumber(count)})`),
      datasets: [{ label: 'Logs', data: entries.map(([, count]) => count), backgroundColor: BLUE, borderRadius: 4, maxBarThickness: 20 }],
    },
    options: {
      animation: false,
      indexAxis: 'y',
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { display: false, beginAtZero: true },
        y: { border: { display: false }, grid: { display: false }, ticks: { font: { size: 12 } } },
      },
    },
  }
}

function StatCard({ label, value, note, tone }: { label: string; value: string; note: string; tone: string }) {
  return (
    <article className={`stat-card ${tone}`}>
      <div className="stat-topline"><span>{label}</span><span className="stat-dot" /></div>
      <strong>{value}</strong>
      <small>{note}</small>
    </article>
  )
}

function DashboardPage({ token, onNavigate }: { token: string; onNavigate: (page: Target) => void }) {
  const [period, setPeriod] = useState('7d')
  const [answer, setAnswer] = useState<{ period: string; stats: Stats } | null>(null)
  const [error, setError] = useState('')
  const stats = answer?.stats

  useEffect(() => {
    let ignore = false
    function load() {
      apiRequest<Stats>(`/stats?period=${period}`, token)
        .then((data) => {
          if (ignore) return
          setAnswer({ period, stats: data })
          setError('')
        })
        .catch((loadError: unknown) => { if (!ignore) setError(errorText(loadError)) })
    }
    load()
    const timer = setInterval(load, REFRESH_MS)
    return () => {
      ignore = true
      clearInterval(timer)
    }
  }, [period, token])

  const charts = useMemo(() => {
    if (!answer) return null
    const { by_severity: severities, by_country: countries } = answer.stats
    return {
      activity: activityConfig(answer.stats, answer.period),
      severity: rankingConfig(SEVERITIES.filter((name) => severities[name]).map((name) => [name, severities[name]])),
      countries: rankingConfig(Object.entries(countries).sort((a, b) => b[1] - a[1]).slice(0, 6)),
    }
  }, [answer])

  const hasActivity = stats?.activity.some((item) => item.success + item.failed > 0)

  return (
    <>
      <section className="welcome-row">
        <div>
          <p className="eyebrow">CENTRE DE SURVEILLANCE</p>
          <h1>Vue d’ensemble</h1>
          <p className="muted">Suivez l’activité de sécurité. Actualisation toutes les 30 secondes.</p>
        </div>
        <button className="button primary" onClick={() => onNavigate('search')} type="button">Explorer les logs <span aria-hidden="true">→</span></button>
      </section>
      {error && <p className="form-error notice" role="alert">{error}</p>}
      <section className="stat-grid" aria-label="Indicateurs clés">
        <StatCard label="Logs indexés" value={formatNumber(stats?.total_logs ?? 0)} note="Depuis le début" tone="blue" />
        <StatCard label="Logs aujourd’hui" value={formatNumber(stats?.logs_today ?? 0)} note="Événements datés du jour" tone="green" />
        <StatCard label="Échecs de connexion" value={formatNumber(stats?.failed ?? 0)} note={`${stats?.success_rate ?? 0} % de connexions réussies`} tone="red" />
        <StatCard label="Fichiers importés" value={formatNumber(stats?.files_count ?? 0)} note="CSV, JSON et TXT" tone="violet" />
      </section>
      <LiveMetrics token={token} />

      {stats && charts && (
        <>
          <section className="panel chart-panel">
            <div className="panel-heading">
              <div><h2>Connexions dans le temps</h2><p className="muted">{period === '24h' ? 'Par heure' : 'Par jour'}, selon la date des événements</p></div>
              <div aria-label="Période" className="period-buttons" role="group">
                {PERIODS.map(([value, label]) => (
                  <button aria-pressed={period === value} className={`period-button${period === value ? ' active' : ''}`} key={value} onClick={() => setPeriod(value)} type="button">{label}</button>
                ))}
              </div>
            </div>
            {hasActivity
              ? <ChartCanvas config={charts.activity} label="Connexions réussies et échouées dans le temps" />
              : <div className="empty-chart">Aucun événement sur cette période. Essayez une période plus longue.</div>}
            {hasActivity && (
              <details className="chart-data">
                <summary>Voir les données</summary>
                <div className="table-scroll"><table>
                  <thead><tr><th>Date</th><th>Réussies</th><th>Échouées</th></tr></thead>
                  <tbody>{stats.activity.filter((item) => item.success + item.failed > 0).map((item) => (
                    <tr key={item.date}><td>{bucketLabel(item.date, answer.period)}</td><td>{item.success}</td><td>{item.failed}</td></tr>
                  ))}</tbody>
                </table></div>
              </details>
            )}
          </section>
          <section className="chart-columns">
            <article className="panel chart-panel">
              <h2>Répartition par sévérité</h2>
              {Object.keys(stats.by_severity).length
                ? <ChartCanvas config={charts.severity} label="Nombre de logs par sévérité" />
                : <div className="empty-state compact">Aucune donnée.</div>}
            </article>
            <article className="panel chart-panel">
              <h2>Pays les plus actifs</h2>
              {Object.keys(stats.by_country).length
                ? <ChartCanvas config={charts.countries} label="Nombre de logs par pays" />
                : <div className="empty-state compact">Aucune donnée.</div>}
            </article>
          </section>
        </>
      )}

      <section className="quick-actions">
        <div><span className="quick-icon">⌕</span><div><strong>Rechercher un événement</strong><p>Filtrer les logs par IP, statut ou période.</p></div><button aria-label="Ouvrir la recherche" onClick={() => onNavigate('search')} type="button">→</button></div>
        <div><span className="quick-icon upload-icon">↑</span><div><strong>Importer un fichier</strong><p>Ajouter un CSV, JSON ou TXT à analyser.</p></div><button aria-label="Ouvrir l’import" onClick={() => onNavigate('upload')} type="button">→</button></div>
      </section>
    </>
  )
}

export default DashboardPage
