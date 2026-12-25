import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { apiRequest, type Role } from './api'
import { errorText, formatDate } from './format'

interface User {
  username: string
  role: Role
  created_by: string | null
  created_at: string | null
  last_login: string | null
}

const ROLES: Array<[Role, string]> = [['lecteur', 'Lecteur'], ['analyste', 'Analyste'], ['admin', 'Admin']]
const RIGHTS: Record<Role, string> = {
  lecteur: 'Consulte les logs, les tableaux de bord et les rapports.',
  analyste: 'En plus : importe des logs, traite les alertes, bloque et débloque des IP.',
  admin: 'En plus : fixe les règles d’alerte et la politique de sécurité, gère les comptes.',
}

function UsersPage({ token, username: currentUser }: { token: string; username: string }) {
  const [users, setUsers] = useState<User[] | null>(null)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<Role>('lecteur')
  const [editing, setEditing] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [deleting, setDeleting] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(() => {
    apiRequest<{ users: User[] }>('/users', token)
      .then((data) => setUsers(data.users))
      .catch((loadError: unknown) => setError(errorText(loadError)))
  }, [token])

  useEffect(load, [load])

  async function send(method: string, path: string, body?: object) {
    setMessage('')
    setError('')
    try {
      const response = await apiRequest<{ message: string }>(path, token, { method, body: body && JSON.stringify(body) })
      setMessage(response.message)
      return true
    } catch (sendError) {
      setError(errorText(sendError))
      return false
    } finally {
      load()
    }
  }

  const path = (name: string) => `/users/${encodeURIComponent(name)}`

  async function create(event: FormEvent) {
    event.preventDefault()
    if (await send('POST', '/users', { username, password, role })) {
      setUsername('')
      setPassword('')
    }
  }

  async function resetPassword(event: FormEvent) {
    event.preventDefault()
    if (await send('PATCH', path(editing), { password: newPassword })) closeEdit()
  }

  function closeEdit() {
    setEditing('')
    setNewPassword('')
  }

  async function remove(name: string) {
    await send('DELETE', path(name))
    setDeleting('')
  }

  return (
    <>
      <section className="page-intro">
        <p className="eyebrow">ADMINISTRATION</p>
        <h1>Utilisateurs</h1>
        <p className="muted">Comptes de connexion à Sentinel et droits de chacun.</p>
      </section>
      {message && <p className="form-success notice" role="status">{message}</p>}
      {error && <p className="form-error notice" role="alert">{error}</p>}

      <form autoComplete="off" className="panel security-panel" onSubmit={(event) => void create(event)}>
        <h2>Créer un compte</h2>
        <div className="filters-grid">
          <label>Nom d’utilisateur<input autoComplete="off" onChange={(event) => setUsername(event.target.value)} placeholder="sami" required value={username} /></label>
          <label>Mot de passe (8 caractères minimum)<input autoComplete="new-password" minLength={8} onChange={(event) => setPassword(event.target.value)} required type="password" value={password} /></label>
          <label>Rôle<select onChange={(event) => setRole(event.target.value as Role)} value={role}>{ROLES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        </div>
        <div className="filter-actions"><span className="muted">{RIGHTS[role]}</span><button className="button primary" type="submit">Créer le compte</button></div>
      </form>

      <section className="panel security-panel">
        <h2>Comptes ({users?.length ?? 0})</h2>
        <div className="table-scroll">
          <table>
            <thead><tr><th>Utilisateur</th><th>Rôle</th><th>Créé par</th><th>Dernière connexion</th><th>Actions</th></tr></thead>
            <tbody>
              {users?.map((user) => {
                const isSelf = user.username === currentUser
                return (
                  <tr key={user.username}>
                    <td>{user.username}{isSelf && ' (vous)'}</td>
                    <td>
                      <select aria-label={`Rôle de ${user.username}`} className="role-select" disabled={isSelf}
                        onChange={(event) => void send('PATCH', path(user.username), { role: event.target.value })} value={user.role}>
                        {ROLES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                      </select>
                    </td>
                    <td>{user.created_by ?? 'installation'}</td>
                    <td className="nowrap">{user.last_login ? formatDate(user.last_login) : 'Jamais'}</td>
                    <td>
                      <span className="button-group">
                        {editing === user.username ? (
                          <form className="button-group" onSubmit={(event) => void resetPassword(event)}>
                            <input aria-label={`Nouveau mot de passe de ${user.username}`} autoComplete="new-password" autoFocus className="role-select" minLength={8}
                              onChange={(event) => setNewPassword(event.target.value)} placeholder="Nouveau mot de passe" required type="password" value={newPassword} />
                            <button className="button primary small" type="submit">Valider</button>
                            <button className="button secondary small" onClick={closeEdit} type="button">Annuler</button>
                          </form>
                        ) : deleting === user.username ? (
                          <>
                            <span>Supprimer ce compte ?</span>
                            <button className="button danger small" onClick={() => void remove(user.username)} type="button">Oui, supprimer</button>
                            <button className="button secondary small" onClick={() => setDeleting('')} type="button">Annuler</button>
                          </>
                        ) : (
                          <>
                            <button className="button secondary small" onClick={() => { setNewPassword(''); setDeleting(''); setEditing(user.username) }} type="button">Mot de passe</button>
                            {!isSelf && <button className="button secondary small" onClick={() => { closeEdit(); setDeleting(user.username) }} type="button">Supprimer</button>}
                          </>
                        )}
                      </span>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <p className="muted users-note">Changer un rôle ou un mot de passe déconnecte immédiatement l’utilisateur concerné.</p>
      </section>
    </>
  )
}

export default UsersPage
