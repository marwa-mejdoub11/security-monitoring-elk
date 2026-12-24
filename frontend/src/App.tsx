import { useEffect, useState, type FormEvent } from 'react'
import { apiRequest, type Role, type SearchFilters, type Session, type Stats } from './api'
import AlertsPage from './AlertsPage'
import FilesPage from './FilesPage'
import { formatDate, formatNumber } from './format'
import HistoryPage from './HistoryPage'
import LiveLogsPage from './LiveLogsPage'
import LiveMetrics from './LiveMetrics'
import ReportPage from './ReportPage'
import SearchPage from './SearchPage'
import SecurityPage from './SecurityPage'
import UploadPage from './UploadPage'
import './App.css'

type Page = 'dashboard' | 'search' | 'upload' | 'files' | 'kibana' | 'alerts' | 'livelogs' | 'security' | 'report' | 'history'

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

function Login({ onLogin }: { onLogin: (username: string, password: string) => Promise<void> }) {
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
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="button primary full-width" disabled={busy} type="submit">
            {busy ? 'Connexion…' : 'Se connecter'}
          </button>
        </form>
        <p className="login-footnote">Accès réservé aux utilisateurs autorisés</p>
      </section>
    </main>
  )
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

function Dashboard({ token, stats, onNavigate }: { token: string; stats: Stats | null; onNavigate: (page: Page) => void }) {
  const severityEntries = Object.entries(stats?.by_severity ?? {}).sort((a, b) => b[1] - a[1]).slice(0, 5)
  const maxSeverity = Math.max(1, ...severityEntries.map(([, count]) => count))
  const hours = stats?.per_hour ?? []
  const maxHour = Math.max(1, ...hours.map((hour) => hour.total))
  const peakHours = hours.slice(-12)

  return (
    <>
      <section className="welcome-row">
        <div>
          <p className="eyebrow">CENTRE DE SURVEILLANCE</p>
          <h1>Vue d’ensemble</h1>
          <p className="muted">Suivez l’activité de sécurité et les événements récents.</p>
        </div>
        <button className="button primary" onClick={() => onNavigate('search')} type="button">Explorer les logs <span aria-hidden="true">→</span></button>
      </section>
      <section className="stat-grid" aria-label="Indicateurs clés">
        <StatCard label="Événements analysés" value={formatNumber(stats?.total_logs ?? 0)} note="Logs indexés" tone="blue" />
        <StatCard label="Échecs détectés" value={formatNumber(stats?.failed ?? 0)} note="Authentifications échouées" tone="red" />
        <StatCard label="Connexions réussies" value={formatNumber(stats?.success ?? 0)} note="Authentifications réussies" tone="green" />
        <StatCard label="Taux de réussite" value={`${stats?.success_rate ?? 0}%`} note="Sur les tentatives d’authentification" tone="violet" />
      </section>
      <LiveMetrics token={token} />
      <section className="dashboard-grid">
        <article className="panel activity-panel">
          <div className="panel-heading">
            <div><h2>Activité récente</h2><p className="muted">Volume de logs par heure</p></div>
            <span className="live-tag"><i /> Données Elasticsearch</span>
          </div>
          {peakHours.length ? (
            <div className="bar-chart" aria-label="Volume de logs par heure">
              {peakHours.map((hour) => (
                <div className="bar-column" key={hour.hour} title={`${formatDate(hour.hour)} : ${hour.total} logs`}>
                  <div className="bar-pair">
                    <span className="bar-total" style={{ height: `${Math.max(4, hour.total / maxHour * 100)}%` }} />
                    <span className="bar-failed" style={{ height: `${Math.max(hour.failed ? 4 : 0, hour.failed / maxHour * 100)}%` }} />
                  </div>
                  <small>{new Date(hour.hour).toLocaleTimeString('fr-FR', { hour: '2-digit' })}</small>
                </div>
              ))}
            </div>
          ) : <div className="empty-chart">Aucune donnée d’activité disponible pour le moment.</div>}
          <div className="chart-legend"><span><i className="legend-total" /> Tous les événements</span><span><i className="legend-failed" /> Échecs</span></div>
        </article>
        <article className="panel severity-panel">
          <div className="panel-heading"><div><h2>Répartition par sévérité</h2><p className="muted">Niveaux détectés</p></div></div>
          {severityEntries.length ? (
            <div className="severity-list">
              {severityEntries.map(([severity, count]) => (
                <div className="severity-row" key={severity}>
                  <div className="severity-label"><span>{severity}</span><strong>{formatNumber(count)}</strong></div>
                  <div className="progress-track"><span style={{ width: `${count / maxSeverity * 100}%` }} /></div>
                </div>
              ))}
            </div>
          ) : <div className="empty-state compact">Les données apparaîtront dès que des logs seront indexés.</div>}
          <button className="text-button" onClick={() => onNavigate('search')} type="button">Consulter les événements <span aria-hidden="true">→</span></button>
        </article>
      </section>
      <section className="quick-actions">
        <div><span className="quick-icon">⌕</span><div><strong>Rechercher un événement</strong><p>Filtrer les logs par IP, statut ou période.</p></div><button aria-label="Ouvrir la recherche" onClick={() => onNavigate('search')} type="button">→</button></div>
        <div><span className="quick-icon upload-icon">↑</span><div><strong>Importer un fichier</strong><p>Ajouter un CSV, JSON ou TXT à analyser.</p></div><button aria-label="Ouvrir l’import" onClick={() => onNavigate('upload')} type="button">→</button></div>
      </section>
    </>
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
  const [stats, setStats] = useState<Stats | null>(null)
  const [searchFilters, setSearchFilters] = useState<Partial<SearchFilters>>({})
  const [pageError, setPageError] = useState('')

  async function login(username: string, password: string) {
    const nextSession = await apiRequest<Session>('/login', '', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    })
    localStorage.setItem('sm_token', nextSession.token)
    localStorage.setItem('sm_username', nextSession.username)
    localStorage.setItem('sm_role', nextSession.role)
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
    localStorage.removeItem('sm_token')
    localStorage.removeItem('sm_username')
    localStorage.removeItem('sm_role')
    setSession(null)
  }

  function navigate(nextPage: Page) {
    setPageError('')
    setSearchFilters({})
    setPage(nextPage)
  }

  useEffect(() => {
    if (!session) return
    let active = true
    if (page === 'dashboard') {
      apiRequest<Stats>('/stats', session.token)
        .then((response) => {
          if (active) {
            setStats(response)
            setPageError('')
          }
        })
        .catch((error: unknown) => { if (active) setPageError(error instanceof Error ? error.message : 'Impossible de charger le tableau de bord.') })
    }
    return () => { active = false }
  }, [page, session])

  if (!session) return <Login onLogin={login} />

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
          <NavigationButton activePage={page} icon="▦" label="Rapport mensuel" onClick={navigate} page="report" />
          {(session.role === 'admin' || session.role === 'analyste') && <NavigationButton activePage={page} icon="⚠" label="Gestion des alertes" onClick={navigate} page="alerts" />}
          {(session.role === 'admin' || session.role === 'analyste') && <NavigationButton activePage={page} icon="📡" label="Logs en temps réel" onClick={navigate} page="livelogs" />}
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
          {page === 'dashboard' && <Dashboard onNavigate={navigate} stats={stats} token={session.token} />}
          {page === 'search' && <SearchPage initialFilters={searchFilters} token={session.token} />}
          {page === 'history' && <HistoryPage onReplay={(filters) => { setSearchFilters(filters); setPage('search') }} token={session.token} />}
          {page === 'upload' && <UploadPage role={session.role} token={session.token} />}
          {page === 'files' && <FilesPage token={session.token} />}
          {page === 'kibana' && <KibanaPage />}
          {page === 'alerts' && <AlertsPage token={session.token} />}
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
