import { useEffect, useRef, useState, type FormEvent } from 'react'
import { apiRequest, downloadFile, type LogRow, type SearchFilters, type SearchResponse } from './api'
import { errorText, formatDate, formatNumber } from './format'
import { SortHeader, type Order } from './SortHeader'

const EMPTY_FILTERS: SearchFilters = {
  q: '', ip: '', status: '', severity: '', country: '', username: '', date_from: '', date_to: '',
}
const COLUMNS = [
  ['@timestamp', 'Date'], ['severity', 'Sévérité'], ['status', 'Statut'],
  ['username', 'Utilisateur'], ['source_ip', 'Adresse IP'], ['country', 'Pays'],
]

interface Query {
  filters: SearchFilters
  page: number
  sort: string
  order: Order
}

function toParams({ filters, sort, order }: Query) {
  const params = new URLSearchParams()
  Object.entries(filters).forEach(([key, value]) => {
    if (value) params.set(key, key.startsWith('date_') ? new Date(value).toISOString() : value)
  })
  if (sort !== '@timestamp' || order !== 'desc') {
    params.set('sort', sort)
    params.set('order', order)
  }
  return params
}

function LogDetails({ id, token, onClose }: { id: string; token: string; onClose: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const [log, setLog] = useState<Record<string, unknown> | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    dialogRef.current?.showModal()
    let ignore = false
    apiRequest<Record<string, unknown>>(`/logs/${encodeURIComponent(id)}`, token)
      .then((data) => { if (!ignore) setLog(data) })
      .catch((loadError: unknown) => { if (!ignore) setError(errorText(loadError)) })
    return () => { ignore = true }
  }, [id, token])

  return (
    <dialog aria-labelledby="log-title" className="log-dialog" onClose={onClose} ref={dialogRef}>
      <h2 id="log-title">Détails du log</h2>
      {error && <p className="form-error" role="alert">{error}</p>}
      {!log && !error && <p className="muted">Chargement…</p>}
      {log && (
        <dl>
          {Object.entries(log).map(([field, value]) => (
            <div key={field}>
              <dt>{field}</dt>
              <dd>{field === '@timestamp' ? `${formatDate(String(value))} (${String(value)})`
                : typeof value === 'object' ? JSON.stringify(value) : String(value)}</dd>
            </div>
          ))}
        </dl>
      )}
      <button className="button primary" onClick={() => dialogRef.current?.close()} type="button">Fermer</button>
    </dialog>
  )
}

function SearchPage({ token, initialFilters }: { token: string; initialFilters: Partial<SearchFilters> }) {
  const [filters, setFilters] = useState<SearchFilters>({ ...EMPTY_FILTERS, ...initialFilters })
  const [query, setQuery] = useState<Query>({ filters, page: 1, sort: '@timestamp', order: 'desc' })
  const [answer, setAnswer] = useState<{ query: Query; result?: SearchResponse; error?: string } | null>(null)
  const [exportError, setExportError] = useState('')
  const [exporting, setExporting] = useState(false)
  const [selected, setSelected] = useState('')
  const busy = answer?.query !== query
  const result = answer?.result

  useEffect(() => {
    let ignore = false
    const params = toParams(query)
    params.set('page', String(query.page))
    params.set('size', '50')
    apiRequest<SearchResponse>(`/logs?${params.toString()}`, token)
      .then((data) => { if (!ignore) setAnswer({ query, result: data }) })
      .catch((searchError: unknown) => { if (!ignore) setAnswer({ query, error: errorText(searchError) }) })
    return () => { ignore = true }
  }, [query, token])

  function search(event: FormEvent) {
    event.preventDefault()
    setExportError('')
    setQuery({ ...query, filters, page: 1 })
  }

  function reset() {
    setExportError('')
    setFilters(EMPTY_FILTERS)
    setQuery({ filters: EMPTY_FILTERS, page: 1, sort: '@timestamp', order: 'desc' })
  }

  async function exportCsv() {
    setExporting(true)
    setExportError('')
    try {
      await downloadFile(`/logs/export?${toParams(query).toString()}`, token, 'logs.csv')
    } catch (downloadError) {
      setExportError(errorText(downloadError))
    } finally {
      setExporting(false)
    }
  }

  function field(key: keyof SearchFilters) {
    return {
      value: filters[key],
      onChange: (event: { target: { value: string } }) => setFilters({ ...filters, [key]: event.target.value }),
    }
  }

  const error = exportError || (busy ? '' : answer?.error)

  return (
    <>
      <section className="page-intro"><p className="eyebrow">EXPLORATION</p><h1>Recherche de logs</h1><p className="muted">Combinez des filtres pour retrouver un événement précis.</p></section>
      <form className="panel filters-panel" onSubmit={search}>
        <div className="filters-grid">
          <label className="wide-field">Texte libre<input placeholder="Message, utilisateur…" {...field('q')} /></label>
          <label>Adresse IP<input placeholder="192.168.1.10 ou 192.168.1.0/24" {...field('ip')} /></label>
          <label>Statut<select {...field('status')}><option value="">Tous</option><option value="failed">Échec</option><option value="success">Réussite</option></select></label>
          <label>Sévérité<select {...field('severity')}><option value="">Toutes</option><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option><option value="critical">Critical</option></select></label>
          <label>Utilisateur<input placeholder="admin" {...field('username')} /></label>
          <label>Pays<input placeholder="Tunisia" {...field('country')} /></label>
          <label>À partir du<input type="datetime-local" {...field('date_from')} /></label>
          <label>Jusqu’au<input type="datetime-local" {...field('date_to')} /></label>
        </div>
        <div className="filter-actions">
          <span className="muted">50 résultats par page</span>
          <span className="button-group">
            <button className="button secondary" onClick={reset} type="button">Réinitialiser</button>
            <button className="button primary" disabled={busy} type="submit">{busy && <span className="spinner" />}{busy ? 'Recherche…' : 'Lancer la recherche'}</button>
          </span>
        </div>
      </form>
      {error && <p className="form-error notice" role="alert">{error}</p>}
      {result && (
        <section aria-busy={busy} className="panel results-panel">
          <div className="panel-heading results-heading">
            <div><h2>Résultats</h2><p className="muted">{formatNumber(result.total)} événement(s) trouvé(s) {result.cached ? '· réponse en cache' : ''}</p></div>
            <button className="button secondary" disabled={!result.total || exporting || busy} onClick={() => void exportCsv()} title="10 000 lignes maximum" type="button">{exporting ? 'Export…' : 'Exporter en CSV'}</button>
          </div>
          {result.results.length ? (
            <div className="table-scroll">
              <table>
                <thead><tr>
                  {COLUMNS.map(([name, label]) => (
                    <SortHeader field={name} key={name} label={label} order={query.order} sort={query.sort}
                      onSort={(sort, order) => setQuery({ ...query, page: 1, sort, order })} />
                  ))}
                  <th>Message</th><th>Actions</th>
                </tr></thead>
                <tbody>
                  {result.results.map((row, index) => <LogTableRow key={row.id ?? index} onDetails={setSelected} row={row} />)}
                </tbody>
              </table>
            </div>
          ) : <div className="empty-state">Aucun événement ne correspond à ces filtres.</div>}
          <div className="pagination">
            <button className="button secondary" disabled={busy || result.page <= 1} onClick={() => setQuery({ ...query, page: result.page - 1 })} type="button">← Précédent</button>
            <span>Page {result.page} sur {Math.max(result.pages, 1)}</span>
            <button className="button secondary" disabled={busy || result.page >= result.pages} onClick={() => setQuery({ ...query, page: result.page + 1 })} type="button">Suivant →</button>
          </div>
        </section>
      )}
      {selected && <LogDetails id={selected} key={selected} onClose={() => setSelected('')} token={token} />}
    </>
  )
}

function LogTableRow({ row, onDetails }: { row: LogRow; onDetails: (id: string) => void }) {
  const status = String(row.status ?? '—')
  return (
    <tr>
      <td className="nowrap">{formatDate(row['@timestamp'])}</td>
      <td>{row.severity ?? '—'}</td>
      <td><span className={`status-pill ${status === 'failed' ? 'failed' : status === 'success' ? 'success' : ''}`}>{status}</span></td>
      <td>{row.username ?? '—'}</td>
      <td className="mono">{row.source_ip ?? '—'}</td>
      <td>{row.country ?? '—'}</td>
      <td className="message-cell">{row.message ?? row.event_type ?? '—'}</td>
      <td><button className="button secondary small" onClick={() => onDetails(row.id ?? '')} type="button">Détails</button></td>
    </tr>
  )
}

export default SearchPage
