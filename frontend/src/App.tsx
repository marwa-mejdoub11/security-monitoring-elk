import { useEffect, useState, type FormEvent } from 'react'
import { apiRequest, type Role, type SearchFilters, type Session } from './api'
import AlertsPage from './AlertsPage'
import DashboardPage from './DashboardPage'
import DetectionPage from './DetectionPage'
import FilesPage from './FilesPage'
import HistoryPage from './HistoryPage'
import LiveLogsPage from './LiveLogsPage'
import ReportPage from './ReportPage'
import SearchPage from './SearchPage'
import SecurityPage from './SecurityPage'
import UploadPage from './UploadPage'
import UsersPage from './UsersPage'
import './App.css'

type Page = 'dashboard' | 'search' | 'upload' | 'files' | 'kibana' | 'alerts' | 'livelogs' | 'security' | 'report' | 'history' | 'users' | 'detection'

const pageTitles: Record<Page, string> = {
  dashboard: 'Vue d’ensemble',
  search: 'Recherche de logs',
  upload: 'Importer des logs',
  files: 'Fichiers importés',
  kibana: 'Visualisations Kibana',
  alerts: 'Gestion des alertes',
  livelogs: 'Logs en temps réel',
  security: 'Sécurité',
  report: 'Rapport mensuel',
  history: 'Historique des recherches',
  users: 'Utilisateurs',
  detection: 'Détection IA',
}

const KIBANA_URL = import.meta.env.VITE_KIBANA_URL || 'http://localhost:5601'
const KIBANA_DASHBOARD_ID = 'security-monitoring-overview'

function storedSession(): Session | null {
  const token = localStorage.getItem('sm_token')
  const username = localStorage.getItem('sm_username')
  const role = localStorage.getItem('sm_role')
  if (token && username && (role === 'admin' || role === 'analyste' || role === 'lecteur')) {
    return { token, username, role: role as Role }
  }
  return null
}

function NavigationButton({
  page,
  activePage,
  label,
  icon,
  onClick,
}: {
  page: Page
  activePage: Page
  label: string
  icon: string
  onClick: (page: Page) => void
}) {
  return (
    <button
      className={`nav-item${activePage === page ? ' active' : ''}`}
      onClick={() => onClick(page)}
      type="button"
    >
      <span className="nav-icon" aria-hidden="true">{icon}</span>
      <span>{label}</span>
    </button>
  )
}

function Login({ notice, onLogin }: { notice: string; onLogin: (username: string, password: string) => Promise<void> }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      await onLogin(username, password)
    } catch (loginError) {
      setError(loginError instanceof Error ? loginError.message : 'Connexion impossible.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="login-page">
      <section className="login-card">
        <div className="brand-mark large" aria-hidden="true">S</div>
        <p className="eyebrow">SECURITY MONITORING</p>
        <h1>Bienvenue</h1>
        <p className="muted">Connectez-vous pour accéder à votre espace de supervision.</p>
        <form className="stack-form login-form" onSubmit={submit}>
          <label>
            Nom d’utilisateur
            <input autoComplete="username" onChange={(event) => setUsername(event.target.value)} required value={username} />
          </label>
          <label>
            Mot de passe
            <input autoComplete="current-password" onChange={(event) => setPassword(event.target.value)} required type="password" value={password} />
          </label>
          {(error || notice) && <p className="form-error" role="alert">{error || notice}</p>}
          <button className="button primary full-width" disabled={busy} type="submit">
            {busy ? 'Connexion…' : 'Se connecter'}
          </button>
        </form>
        <p className="login-footnote">Accès réservé aux utilisateurs autorisés</p>
      </section>
    </main>
  )
}

function KibanaPage() {
  return (
    <>
      <section className="page-intro page-intro-actions">
        <div><p className="eyebrow">ANALYSE VISUELLE</p><h1>Visualisations Kibana</h1><p className="muted">Explorez les tableaux de bord ELK dans Kibana.</p></div>
        <a className="button secondary" href={`${KIBANA_URL}/app/dashboards#/view/${KIBANA_DASHBOARD_ID}?_g=(time:(from:now-90d,to:now))`} rel="noreferrer" target="_blank">Ouvrir Kibana ↗</a>
      </section>
      <section className="panel kibana-panel">
        <div className="kibana-frame-heading"><strong>Kibana</strong><span>{KIBANA_URL}</span></div>
        <iframe allow="fullscreen" className="kibana-frame" src={`${KIBANA_URL}/app/dashboards#/view/${KIBANA_DASHBOARD_ID}?embed=true&_g=(time:(from:now-90d,to:now))`} title="Tableau de bord Kibana" />
        <p className="muted kibana-note">Si le contenu ne s’affiche pas dans ce cadre, utilisez « Ouvrir Kibana » pour accéder directement à l’interface.</p>
      </section>
    </>
  )
}

function App() {
  const [session, setSession] = useState<Session | null>(storedSession)
  const [page, setPage] = useState<Page>('dashboard')
  const [searchFilters, setSearchFilters] = useState<Partial<SearchFilters>>({})
  const [pageError, setPageError] = useState('')
  const [loginNotice, setLoginNotice] = useState('')

  // Session expirée, compte supprimé ou rôle changé : retour à la page de connexion
  useEffect(() => {
    const onExpired = () => {
      closeSession()
      setLoginNotice('Votre session est terminée. Reconnectez-vous.')
    }
    window.addEventListener('session-expired', onExpired)
    return () => window.removeEventListener('session-expired', onExpired)
  }, [])

  function closeSession() {
    localStorage.removeItem('sm_token')
    localStorage.removeItem('sm_username')
    localStorage.removeItem('sm_role')
    setPageError('')
    setSession(null)
  }

  async function login(username: string, password: string) {
    const nextSession = await apiRequest<Session>('/login', '', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    })
    localStorage.setItem('sm_token', nextSession.token)
    localStorage.setItem('sm_username', nextSession.username)
    localStorage.setItem('sm_role', nextSession.role)
    setLoginNotice('')
    setSession(nextSession)
    setPage('dashboard')
  }

  async function logout() {
    if (session) {
      try {
        await apiRequest('/logout', session.token, { method: 'POST' })
      } catch (logoutError) {
        setPageError(logoutError instanceof Error ? logoutError.message : 'La déconnexion côté serveur a échoué.')
      }
    }
    closeSession()
    setLoginNotice('')
  }

  function navigate(nextPage: Page) {
    setPageError('')
    setSearchFilters({})
    setPage(nextPage)
  }

  if (!session) return <Login notice={loginNotice} onLogin={login} />

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#" onClick={(event) => { event.preventDefault(); navigate('dashboard') }}>
          <span className="brand-mark">S</span>
          <span><strong>Sentinel</strong><small>SECURITY MONITORING</small></span>
        </a>
        <p className="nav-caption">ESPACE DE TRAVAIL</p>
        <nav className="main-nav" aria-label="Navigation principale">
          <NavigationButton activePage={page} icon="⌂" label="Vue d’ensemble" onClick={navigate} page="dashboard" />
          <NavigationButton activePage={page} icon="⌕" label="Recherche de logs" onClick={navigate} page="search" />
          <NavigationButton activePage={page} icon="↺" label="Historique" onClick={navigate} page="history" />
          {(session.role === 'admin' || session.role === 'analyste') && <NavigationButton activePage={page} icon="↑" label="Importer des logs" onClick={navigate} page="upload" />}
          <NavigationButton activePage={page} icon="▤" label="Fichiers importés" onClick={navigate} page="files" />
          <NavigationButton activePage={page} icon="◫" label="Visualisations Kibana" onClick={navigate} page="kibana" />
          <NavigationButton activePage={page} icon="⛨" label="Sécurité" onClick={navigate} page="security" />
          <NavigationButton activePage={page} icon="◎" label="Détection IA" onClick={navigate} page="detection" />
          <NavigationButton activePage={page} icon="▦" label="Rapport mensuel" onClick={navigate} page="report" />
          {(session.role === 'admin' || session.role === 'analyste') && <NavigationButton activePage={page} icon="⚠" label="Gestion des alertes" onClick={navigate} page="alerts" />}
          {(session.role === 'admin' || session.role === 'analyste') && <NavigationButton activePage={page} icon="📡" label="Logs en temps réel" onClick={navigate} page="livelogs" />}
          {session.role === 'admin' && <NavigationButton activePage={page} icon="☺" label="Utilisateurs" onClick={navigate} page="users" />}
        </nav>
        <div className="sidebar-bottom">
          <div className="system-status"><i /><span><strong>Système opérationnel</strong><small>ELK · Redis · MongoDB</small></span></div>
          <button className="logout-button" onClick={() => void logout()} type="button"><span aria-hidden="true">↪</span> Déconnexion</button>
        </div>
      </aside>
      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumbs"><span>Workspace</span><span aria-hidden="true">/</span><strong>{pageTitles[page]}</strong></div>
          <div className="user-menu"><span className="user-avatar">{session.username.slice(0, 1).toUpperCase()}</span><span><strong>{session.username}</strong><small>{session.role}</small></span><button aria-label="Se déconnecter" className="icon-button" onClick={() => void logout()} type="button">↗</button></div>
        </header>
        <div className="content-area">
          {pageError && <p className="form-error notice" role="alert">{pageError}</p>}
          {page === 'dashboard' && <DashboardPage onNavigate={navigate} token={session.token} />}
          {page === 'search' && <SearchPage initialFilters={searchFilters} token={session.token} />}
          {page === 'users' && session.role === 'admin' && <UsersPage token={session.token} username={session.username} />}
          {page === 'detection' && <DetectionPage onShowLogs={(ip) => { setSearchFilters({ ip }); setPage('search') }} role={session.role} token={session.token} />}
          {page === 'history' && <HistoryPage onReplay={(filters) => { setSearchFilters(filters); setPage('search') }} token={session.token} />}
          {page === 'upload' && <UploadPage role={session.role} token={session.token} />}
          {page === 'files' && <FilesPage token={session.token} />}
          {page === 'kibana' && <KibanaPage />}
          {page === 'alerts' && <AlertsPage role={session.role} token={session.token} />}
          {page === 'security' && <SecurityPage role={session.role} token={session.token} />}
          {page === 'report' && <ReportPage token={session.token} />}
          {page === 'livelogs' && <LiveLogsPage token={session.token} />}
          <footer className="app-footer"><span>Security Monitoring ELK</span><span>Surveillance centralisée des événements</span></footer>
        </div>
      </main>
    </div>
  )
}

export default App
