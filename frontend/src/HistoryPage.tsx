import { useEffect, useState } from 'react'
import { apiRequest, type SearchFilters } from './api'
import { errorText, formatDate, formatNumber } from './format'

interface HistoryItem {
  id: string
  filters: Partial<SearchFilters>
  search_date: string
  results_count: number
}

const LABELS: Record<string, string> = {
  q: 'Texte', ip: 'IP', status: 'Statut', severity: 'Sévérité', country: 'Pays',
  username: 'Utilisateur', date_from: 'Depuis', date_to: 'Jusqu’au',
}

/** Date ISO (UTC) vers la valeur d'un champ datetime-local (heure locale). */
function toLocalInput(value: string) {
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

function HistoryPage({ token, onReplay }: { token: string; onReplay: (filters: Partial<SearchFilters>) => void }) {
  const [history, setHistory] = useState<HistoryItem[] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let ignore = false
    apiRequest<{ history: HistoryItem[] }>('/search/history', token)
      .then((data) => { if (!ignore) setHistory(data.history) })
      .catch((loadError: unknown) => { if (!ignore) setError(errorText(loadError)) })
    return () => { ignore = true }
  }, [token])

  function replay(filters: Partial<SearchFilters>) {
    const next = { ...filters }
    if (next.date_from) next.date_from = toLocalInput(next.date_from)
    if (next.date_to) next.date_to = toLocalInput(next.date_to)
    onReplay(next)
  }

  async function clear() {
    try {
      await apiRequest('/search/history', token, { method: 'DELETE' })
      setHistory([])
    } catch (clearError) {
      setError(errorText(clearError))
    }
  }

  return (
    <>
      <section className="page-intro page-intro-actions">
        <div><p className="eyebrow">EXPLORATION</p><h1>Historique des recherches</h1><p className="muted">Vos 50 dernières recherches, à relancer en un clic.</p></div>
        {!!history?.length && <button className="button secondary" onClick={() => void clear()} type="button">Effacer l’historique</button>}
      </section>
      {error && <p className="form-error notice" role="alert">{error}</p>}
      <section className="panel results-panel">
        {history?.length ? (
          <div className="table-scroll"><table>
            <thead><tr><th>Date</th><th>Filtres</th><th>Résultats</th><th>Action</th></tr></thead>
            <tbody>{history.map((item) => (
              <tr key={item.id}>
                <td className="nowrap">{formatDate(item.search_date)}</td>
                <td className="message-cell">{Object.entries(item.filters).map(([key, value]) => `${LABELS[key] ?? key} : ${key.startsWith('date_') ? formatDate(value) : value}`).join(' · ')}</td>
                <td>{formatNumber(item.results_count)}</td>
                <td><button className="button secondary small" onClick={() => replay(item.filters)} type="button">Relancer</button></td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <div className="empty-state">{history || error ? 'Aucune recherche enregistrée.' : 'Chargement…'}</div>}
      </section>
    </>
  )
}

export default HistoryPage
