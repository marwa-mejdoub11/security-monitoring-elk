import { useEffect, useState } from 'react'
import { apiRequest, downloadFile } from './api'

interface Report {
  label: string
  complete: boolean
  connections: {
    total: number
    success: number
    failed: number
    failure_rate: number
    unique_ips: number
    top_failed_ips: Array<{ name: string; failures: number }>
    top_targeted_users: Array<{ name: string; failures: number }>
    unauthorized_countries: Array<{ country: string; success: number; failed: number }>
  }
  alerts: {
    total: number
    handled: number
    resolved: number
    mean_resolution_minutes: number | null
  }
  blocks: Array<{ ip: string; reason: string; blocked_by: string; blocked_at: string; unblocked_by: string | null }>
  controls: Array<{ name: string; ok: boolean; detail: string }>
}

const currentMonth = new Date().toISOString().slice(0, 7)
const errorText = (error: unknown) => (error instanceof Error ? error.message : 'Une erreur est survenue.')

function ReportTable({ title, headers, rows, empty }: {
  title: string
  headers: string[]
  rows: Array<Array<string | number>>
  empty: string
}) {
  return (
    <section className="panel report-panel">
      <h2>{title}</h2>
      {rows.length ? (
        <div className="table-scroll">
          <table>
            <thead><tr>{headers.map((header) => <th key={header}>{header}</th>)}</tr></thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={index}>{row.map((value, column) => <td key={headers[column]}>{value}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="muted">{empty}</p>}
    </section>
  )
}

function ReportPage({ token }: { token: string }) {
  const [month, setMonth] = useState(currentMonth)
  const [report, setReport] = useState<Report | null>(null)
  const [error, setError] = useState('')
  const [downloading, setDownloading] = useState(false)

  useEffect(() => {
    if (!month) return
    let ignore = false
    apiRequest<Report>(`/reports/monthly?month=${month}`, token)
      .then((data) => { if (!ignore) setReport(data) })
      .catch((loadError: unknown) => { if (!ignore) setError(errorText(loadError)) })
    return () => { ignore = true }
  }, [month, token])

  function changeMonth(nextMonth: string) {
    setMonth(nextMonth)
    setReport(null)
    setError('')
  }

  async function download() {
    setDownloading(true)
    setError('')
    try {
      await downloadFile(`/reports/monthly/pdf?month=${month}`, token, `rapport-conformite-${month}.pdf`)
    } catch (downloadError) {
      setError(errorText(downloadError))
    } finally {
      setDownloading(false)
    }
  }

  const cards = report ? [
    { label: 'Tentatives de connexion', value: report.connections.total, note: `${report.connections.unique_ips} adresse(s) IP différente(s)`, tone: 'blue' },
    { label: 'Taux d’échec', value: `${report.connections.failure_rate} %`, note: `${report.connections.failed} échecs`, tone: 'red' },
    { label: 'IP bloquées', value: report.blocks.length, note: 'Pendant ce mois', tone: 'violet' },
    { label: 'Alertes prises en charge', value: `${report.alerts.handled}/${report.alerts.total}`, note: report.alerts.mean_resolution_minutes === null ? 'Aucune alerte résolue' : `Résolution en ${report.alerts.mean_resolution_minutes} min en moyenne`, tone: 'green' },
  ] : []

  return (
    <>
      <section className="page-intro report-intro">
        <div>
          <p className="eyebrow">CONFORMITÉ</p>
          <h1>Rapport mensuel</h1>
          <p className="muted">Bilan des connexions, des blocages et des alertes du mois (dates en UTC).</p>
        </div>
        <div className="report-actions">
          <label>Mois<input max={currentMonth} onChange={(event) => changeMonth(event.target.value)} type="month" value={month} /></label>
          <button className="button primary" disabled={!report || downloading} onClick={() => void download()} type="button">
            {downloading ? 'Préparation…' : 'Télécharger le PDF'}
          </button>
        </div>
      </section>
      {error && <p className="form-error notice" role="alert">{error}</p>}
      {!report && !error && <div className="empty-state">{month ? 'Calcul du rapport…' : 'Choisissez un mois.'}</div>}

      {report && (
        <>
          <section aria-label="Indicateurs du mois" className="stat-grid">
            {cards.map((card) => (
              <article className={`stat-card ${card.tone}`} key={card.label}>
                <div className="stat-topline"><span>{card.label}</span><span className="stat-dot" /></div>
                <strong>{card.value}</strong>
                <small>{card.note}</small>
              </article>
            ))}
          </section>

          <section className="panel report-panel">
            <h2>Contrôles de {report.label}</h2>
            {!report.complete && <p className="muted">Mois en cours : chiffres provisoires.</p>}
            <ul className="control-list">
              {report.controls.map((control) => (
                <li key={control.name}>
                  <span className={`control-badge ${control.ok ? 'ok' : 'ko'}`}>{control.ok ? 'Conforme' : 'Non conforme'}</span>
                  <span>{control.name}</span>
                  <span className="muted">{control.detail}</span>
                </li>
              ))}
            </ul>
          </section>

          <div className="report-columns">
            <ReportTable empty="Aucune connexion depuis un pays non autorisé." headers={['Pays', 'Réussies', 'Échouées']}
              rows={report.connections.unauthorized_countries.map((item) => [item.country, item.success, item.failed])} title="Pays non autorisés" />
            <ReportTable empty="Aucun échec de connexion." headers={['Adresse IP', 'Échecs']}
              rows={report.connections.top_failed_ips.map((item) => [item.name, item.failures])} title="IP avec le plus d’échecs" />
            <ReportTable empty="Aucun échec de connexion." headers={['Utilisateur', 'Échecs']}
              rows={report.connections.top_targeted_users.map((item) => [item.name, item.failures])} title="Comptes les plus visés" />
          </div>
          <ReportTable empty="Aucune IP bloquée ce mois-ci." headers={['Adresse IP', 'Raison', 'Bloquée le', 'Par', 'Débloquée par']}
            rows={report.blocks.map((block) => [block.ip, block.reason, new Date(block.blocked_at).toLocaleString('fr-FR', { timeZone: 'UTC' }), block.blocked_by, block.unblocked_by ?? '-'])}
            title={`IP bloquées (${report.blocks.length})`} />
        </>
      )}
    </>
  )
}

export default ReportPage
