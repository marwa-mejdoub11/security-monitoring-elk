import { useEffect, useState } from 'react'
import { apiRequest, type FilesResponse } from './api'
import { errorText, formatDate, formatNumber, formatSize } from './format'
import { SortHeader, type Order } from './SortHeader'

const COLUMNS = [
  ['filename', 'Nom du fichier'], ['file_type', 'Format'], ['upload_date', 'Date d’import'],
  ['status', 'État'], ['total_logs', 'Indexés / total'], ['file_size', 'Taille'],
]
const FIRST_QUERY = { page: 1, sort: 'upload_date', order: 'desc' as Order, status: '', from: '', to: '' }

function FilesPage({ token }: { token: string }) {
  const [query, setQuery] = useState(FIRST_QUERY)
  const [answer, setAnswer] = useState<{ query: typeof FIRST_QUERY; data?: FilesResponse; error?: string } | null>(null)
  const busy = answer?.query !== query
  const data = answer?.data

  useEffect(() => {
    let ignore = false
    const params = new URLSearchParams({ page: String(query.page), size: '10', sort: query.sort, order: query.order })
    if (query.status) params.set('status', query.status)
    if (query.from) params.set('date_from', new Date(`${query.from}T00:00:00`).toISOString())
    if (query.to) params.set('date_to', new Date(`${query.to}T23:59:59.999`).toISOString())
    apiRequest<FilesResponse>(`/files?${params.toString()}`, token)
      .then((response) => { if (!ignore) setAnswer({ query, data: response }) })
      .catch((loadError: unknown) => { if (!ignore) setAnswer({ query, error: errorText(loadError) }) })
    return () => { ignore = true }
  }, [query, token])

  const change = (next: Partial<typeof FIRST_QUERY>) => setQuery({ ...query, page: 1, ...next })

  return (
    <>
      <section className="page-intro page-intro-actions">
        <div><p className="eyebrow">INGESTION</p><h1>Fichiers importés</h1><p className="muted">Suivez l’état d’indexation des fichiers envoyés.</p></div>
        <button className="button secondary" disabled={busy} onClick={() => setQuery({ ...query })} type="button">↻ Actualiser</button>
      </section>
      {!busy && answer?.error && <p className="form-error notice" role="alert">{answer.error}</p>}
      <section className="panel filters-panel">
        <div className="filters-grid">
          <label>État<select onChange={(event) => change({ status: event.target.value })} value={query.status}><option value="">Tous</option><option value="indexed">Indexé</option><option value="pending">En attente</option></select></label>
          <label>Importé à partir du<input max={query.to} onChange={(event) => change({ from: event.target.value })} type="date" value={query.from} /></label>
          <label>Jusqu’au<input min={query.from} onChange={(event) => change({ to: event.target.value })} type="date" value={query.to} /></label>
        </div>
        <div className="filter-actions"><span className="muted">{data ? `${formatNumber(data.total)} fichier(s)` : ''}</span><button className="button secondary" onClick={() => setQuery({ ...FIRST_QUERY })} type="button">Réinitialiser</button></div>
      </section>
      <section aria-busy={busy} className="panel results-panel">
        {data?.files.length ? (
          <>
            <div className="table-scroll"><table>
              <thead><tr>{COLUMNS.map(([name, label]) => (
                <SortHeader field={name} key={name} label={label} onSort={(sort, order) => change({ sort, order })} order={query.order} sort={query.sort} />
              ))}</tr></thead>
              <tbody>{data.files.map((file) => (
                <tr key={file.id}>
                  <td className="filename-cell">{file.filename}</td>
                  <td>{file.file_type}</td>
                  <td className="nowrap">{formatDate(file.upload_date)}</td>
                  <td><span className={`status-pill ${file.status === 'indexed' ? 'success' : ''}`}>{file.status === 'indexed' ? 'Indexé' : 'En attente'}</span></td>
                  <td>{formatNumber(file.indexed_logs)} / {formatNumber(file.total_logs)}</td>
                  <td>{formatSize(file.file_size)}</td>
                </tr>
              ))}</tbody>
            </table></div>
            <div className="pagination">
              <button className="button secondary" disabled={busy || data.page <= 1} onClick={() => setQuery({ ...query, page: data.page - 1 })} type="button">← Précédent</button>
              <span>Page {data.page} sur {Math.max(data.pages, 1)}</span>
              <button className="button secondary" disabled={busy || data.page >= data.pages} onClick={() => setQuery({ ...query, page: data.page + 1 })} type="button">Suivant →</button>
            </div>
          </>
        ) : <div className="empty-state">{busy ? 'Chargement des fichiers…' : 'Aucun fichier ne correspond.'}</div>}
      </section>
    </>
  )
}

export default FilesPage
