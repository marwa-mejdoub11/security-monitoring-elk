import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { apiRequest, type Role } from './api'

interface BlockedIp {
  ip: string
  reason: string
  blocked_by: string
  blocked_at: string
  expires_at: string
}

interface Policy {
  max_failures: number
  window_minutes: number
  block_minutes: number
  allowed_countries: string[]
  emails: string[]
  known_countries: string[]
}

const formatDate = (value: string) => new Date(value).toLocaleString('fr-FR')
const errorText = (error: unknown) => (error instanceof Error ? error.message : 'Une erreur est survenue.')

function SecurityPage({ token, role }: { token: string; role: Role }) {
  const [blocked, setBlocked] = useState<BlockedIp[]>([])
  const [policy, setPolicy] = useState<Policy | null>(null)
  const [emails, setEmails] = useState('')
  const [newCountry, setNewCountry] = useState('')
  const [ip, setIp] = useState('')
  const [reason, setReason] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const canBlock = role === 'admin' || role === 'analyste'
  const isAdmin = role === 'admin'

  const loadBlocked = useCallback(() => {
    apiRequest<{ blocked: BlockedIp[] }>('/security/blocked', token)
      .then((data) => setBlocked(data.blocked))
      .catch((loadError: unknown) => setError(errorText(loadError)))
  }, [token])

  useEffect(() => {
    loadBlocked()
    const refresh = setInterval(loadBlocked, 10000)
    apiRequest<Policy>('/security/policy', token)
      .then((data) => {
        setPolicy(data)
        setEmails(data.emails.join(', '))
      })
      .catch((loadError: unknown) => setError(errorText(loadError)))
    return () => clearInterval(refresh)
  }, [token, loadBlocked])

  async function run(action: () => Promise<unknown>, success: string) {
    setError('')
    setMessage('')
    try {
      await action()
      setMessage(success)
      loadBlocked()
      return true
    } catch (actionError) {
      setError(errorText(actionError))
      return false
    }
  }

  async function block(event: FormEvent) {
    event.preventDefault()
    const body = JSON.stringify({ ip, reason })
    if (await run(() => apiRequest('/security/blocked', token, { method: 'POST', body }), `${ip} bloquée.`)) {
      setIp('')
      setReason('')
    }
  }

  function savePolicy(event: FormEvent) {
    event.preventDefault()
    if (!policy) return
    const body = JSON.stringify({ ...policy, emails: emails.split(',').map((email) => email.trim()).filter(Boolean) })
    void run(() => apiRequest('/security/policy', token, { method: 'PUT', body }), 'Politique de sécurité enregistrée.')
  }

  function toggleCountry(country: string) {
    if (!policy) return
    const allowed = policy.allowed_countries.includes(country)
      ? policy.allowed_countries.filter((item) => item !== country)
      : [...policy.allowed_countries, country]
    setPolicy({ ...policy, allowed_countries: allowed })
  }

  function addCountry() {
    const country = newCountry.trim()
    if (!policy || !country) return
    if (!policy.allowed_countries.includes(country)) toggleCountry(country)
    setNewCountry('')
  }

  const countries = policy ? [...new Set([...policy.known_countries, ...policy.allowed_countries])].sort() : []

  return (
    <>
      <section className="page-intro">
        <p className="eyebrow">PROTECTION</p>
        <h1>Sécurité</h1>
        <p className="muted">IP bloquées automatiquement et pays autorisés à se connecter.</p>
      </section>
      {message && <p className="form-success" role="status">{message}</p>}
      {error && <p className="form-error notice" role="alert">{error}</p>}

      <section className="panel security-panel">
        <h2>IP bloquées ({blocked.length})</h2>
        {blocked.length ? (
          <div className="table-scroll">
            <table>
              <thead><tr><th>Adresse IP</th><th>Raison</th><th>Bloquée par</th><th>Depuis</th><th>Jusqu’au</th>{canBlock && <th>Action</th>}</tr></thead>
              <tbody>
                {blocked.map((item) => (
                  <tr key={item.ip}>
                    <td className="mono">{item.ip}</td>
                    <td>{item.reason}</td>
                    <td>{item.blocked_by}</td>
                    <td className="nowrap">{formatDate(item.blocked_at)}</td>
                    <td className="nowrap">{formatDate(item.expires_at)}</td>
                    {canBlock && (
                      <td>
                        <button className="button secondary small" type="button" onClick={() => void run(
                          () => apiRequest(`/security/blocked/${encodeURIComponent(item.ip)}`, token, { method: 'DELETE' }),
                          `${item.ip} débloquée.`,
                        )}>Débloquer</button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <div className="empty-state compact">Aucune IP bloquée pour le moment.</div>}

        {canBlock && (
          <form className="security-block-form filters-grid" onSubmit={(event) => void block(event)}>
            <label>Bloquer une IP<input onChange={(event) => setIp(event.target.value)} placeholder="203.0.113.10" required value={ip} /></label>
            <label>Raison<input onChange={(event) => setReason(event.target.value)} placeholder="Blocage manuel" value={reason} /></label>
            <button className="button primary" type="submit">Bloquer</button>
          </form>
        )}
      </section>

      {policy && (
        <form className="panel security-panel" onSubmit={savePolicy}>
          <h2>Politique de sécurité</h2>
          <fieldset className="security-fields" disabled={!isAdmin}>
            <div className="filters-grid">
              <label>Échecs avant blocage<input min="2" onChange={(event) => setPolicy({ ...policy, max_failures: Number(event.target.value) })} required type="number" value={policy.max_failures} /></label>
              <label>Dans une fenêtre de (minutes)<input min="1" onChange={(event) => setPolicy({ ...policy, window_minutes: Number(event.target.value) })} required type="number" value={policy.window_minutes} /></label>
              <label>Durée du blocage (minutes)<input min="1" onChange={(event) => setPolicy({ ...policy, block_minutes: Number(event.target.value) })} required type="number" value={policy.block_minutes} /></label>
            </div>
            <h3>Pays autorisés</h3>
            <p className="muted">Une connexion depuis un pays non coché déclenche une alerte.</p>
            <div className="country-list">
              {countries.map((country) => (
                <label className="checkbox-label" key={country}>
                  <input checked={policy.allowed_countries.includes(country)} onChange={() => toggleCountry(country)} type="checkbox" />
                  <span>{country}</span>
                </label>
              ))}
            </div>
            <div className="filters-grid security-extra">
              <label>Ajouter un pays (nom utilisé dans les logs)
                <span className="inline-field">
                  <input onChange={(event) => setNewCountry(event.target.value)} placeholder="Italy" value={newCountry} />
                  <button className="button secondary" onClick={addCountry} type="button">Ajouter</button>
                </span>
              </label>
              <label className="wide-field">Emails du SOC (séparés par des virgules)<input onChange={(event) => setEmails(event.target.value)} placeholder="soc@exemple.tn" value={emails} /></label>
            </div>
          </fieldset>
          {isAdmin
            ? <button className="button primary" type="submit">Enregistrer la politique</button>
            : <p className="muted">Seul un administrateur peut modifier cette politique.</p>}
        </form>
      )}
    </>
  )
}

export default SecurityPage
