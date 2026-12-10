import React, { createContext, lazy, Suspense, useContext, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, NavLink, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { Atom, BookOpen, ChartNoAxesCombined, ChevronLeft, ChevronRight, CircleHelp, LayoutDashboard, LogOut, Menu, MessageSquare, Plus, Search, Settings, ShieldAlert, Trash2, X } from 'lucide-react'
import { MotionConfig, motion } from 'motion/react'
import { Toaster, toast } from 'react-hot-toast'
import { api, errorMessage } from './api'
import { Brand, Landing, ModelPill } from './visuals'
import { History, Knowledge, Models, SettingsPage, Skeleton } from './pages'
import './styles.css'

const AuthContext = createContext(null)
const Chat = lazy(() => import('./chat'))
const Admin = lazy(() => import('./admin'))
document.documentElement.dataset.compact = String(localStorage.getItem('nova-compact') === 'true')

function AuthForm({ register = false }) {
  const { user, setUser } = useContext(AuthContext)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const navigate = useNavigate()
  if (user) return <Navigate to="/chat" replace />
  async function submit(event) {
    event.preventDefault()
    const values = Object.fromEntries(new FormData(event.currentTarget))
    setBusy(true)
    setError('')
    try {
      const { data } = await api.post('/auth/' + (register ? 'register' : 'login'), values)
      setUser(data.user)
      navigate('/chat')
    } catch (error) {
      setError(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }
  return (
    <main className="auth-screen">
      <Link className="auth-brand" to="/"><Brand /></Link>
      <div aria-hidden="true" className="auth-glow" />
      <motion.section className="auth-panel" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}>
        <Link className="back-link" to="/"><ChevronLeft size={16} /> Back to home</Link>
        <h1>{register ? 'Create an account' : 'Welcome back'}</h1>
        <p>{register ? 'Start your private workspace with Nova.' : 'Sign in to continue to Nova.'}</p>
        <form onSubmit={submit}>
          {register && <label>Name<input autoComplete="name" name="name" required maxLength={70} /></label>}
          <label>Email<input autoComplete="email" name="email" type="email" required maxLength={254} /></label>
          <label>Password<input autoComplete={register ? 'new-password' : 'current-password'} name="password" type="password" required minLength={register ? 10 : undefined} maxLength={128} /></label>
          {register && <span className="form-hint">Use at least 10 characters.</span>}
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="primary-button" disabled={busy}>{busy ? 'Please wait…' : register ? 'Create account' : 'Sign in'} <ChevronRight size={18} /></button>
        </form>
        <p className="auth-switch">{register ? 'Already have an account?' : 'Need an account?'} <Link to={register ? '/login' : '/register'}>{register ? 'Sign in' : 'Register'}</Link></p>
      </motion.section>
    </main>
  )
}

const primaryNav = [
  ['/chat', 'Nova Chat', MessageSquare],
  ['/knowledge', 'Knowledge Explorer', BookOpen],
  ['/models', 'Model Status', Atom],
  ['/settings', 'Settings', Settings],
]
const adminNav = [
  ['/admin', 'Admin Dashboard', LayoutDashboard],
  ['/admin/security', 'Security Monitoring', ShieldAlert],
  ['/admin/evaluations', 'Evaluations', ChartNoAxesCombined],
]

function Workspace() {
  const { user, setUser } = useContext(AuthContext)
  const [conversations, setConversations] = useState([])
  const [modelStatus, setModelStatus] = useState(null)
  const [sidebar, setSidebar] = useState(false)
  const [searchOpen, setSearchOpen] = useState(false)
  const [search, setSearch] = useState('')
  const navigate = useNavigate()
  const location = useLocation()

  async function refresh() {
    const { data } = await api.get('/conversations')
    setConversations(data.conversations)
  }

  async function refreshModels() {
    const { data } = await api.get('/models')
    setModelStatus(data)
  }

  useEffect(() => {
    if (!user) return
    refresh().catch((error) => toast.error(errorMessage(error)))
    refreshModels().catch(() => {})
    const timer = setInterval(() => refreshModels().catch(() => {}), 45000)
    return () => clearInterval(timer)
  }, [user])

  if (!user) return <Navigate to="/login" replace />

  async function remove(id) {
    if (!window.confirm('Delete this conversation and all its messages?')) return
    try {
      await api.delete('/conversations/' + id)
      if (location.pathname === '/chat/' + id) navigate('/chat')
      await refresh()
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  async function logout() {
    try {
      await api.post('/auth/logout')
      setUser(null)
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  function toggleSearch() {
    setSearchOpen((open) => !open)
    setSearch('')
  }

  const filtered = conversations.filter((entry) => entry.title.toLowerCase().includes(search.toLowerCase()))
  const navItems = (items) => items.map(([to, label, Icon]) => (
    <NavLink key={to} to={to} end={to !== '/chat'} onClick={() => setSidebar(false)} className="nav-item">
      <Icon size={17} strokeWidth={1.75} /> {label}
    </NavLink>
  ))
  const currentNav = [...primaryNav, ...adminNav].find(([path]) => path === location.pathname)
  const pageLabel = currentNav?.[1] ?? (location.pathname === '/history' ? 'Conversation History' : 'Nova Chat')

  return (
    <div className="workspace">
      {sidebar && <button className="sidebar-backdrop" onClick={() => setSidebar(false)} aria-label="Close navigation" />}
      <aside className={'sidebar' + (sidebar ? ' sidebar-open' : '')}>
        <div className="sidebar-top"><Link to="/" aria-label="Griphens Nova home"><Brand /></Link><button className="icon-button sidebar-close" onClick={() => setSidebar(false)} aria-label="Close menu"><X size={19} /></button></div>
        <div className="sidebar-actions">
          <Link className="new-chat" to="/chat" onClick={() => setSidebar(false)}><Plus size={18} /> New chat</Link>
          <button className="icon-button sidebar-search" aria-label="Search conversations" onClick={toggleSearch} aria-expanded={searchOpen}><Search size={17} /></button>
        </div>
        <nav className="sidebar-nav" aria-label="Workspace">{navItems(primaryNav)}</nav>
        <section className="sidebar-history" aria-label="Recent conversations">
          <div className="sidebar-label"><Link to="/history" onClick={() => setSidebar(false)}>Recent chats</Link><ChevronRight size={14} /></div>
          {searchOpen && <input className="history-search" autoFocus placeholder="Find a chat…" aria-label="Find a chat" value={search} onChange={(event) => setSearch(event.target.value)} />}
          {filtered.slice(0, search ? 20 : 8).map((entry) => (
            <div className="history-row" key={entry.id}>
              <NavLink to={'/chat/' + entry.id} onClick={() => setSidebar(false)} title={entry.title}>{entry.title}</NavLink>
              <button className="icon-button row-remove" title="Delete conversation" aria-label={'Delete ' + entry.title} onClick={() => remove(entry.id)}><Trash2 size={14} /></button>
            </div>
          ))}
          {filtered.length === 0 && <p className="sidebar-empty">{search ? 'No matching chats' : 'Your chats will appear here'}</p>}
        </section>
        {user.role === 'admin' && <nav className="sidebar-nav admin-nav" aria-label="Administration">{navItems(adminNav)}</nav>}
        <div className="sidebar-bottom">
          <span className="avatar" aria-hidden="true">{user.name?.trim().slice(0, 1).toUpperCase() || 'N'}</span>
          <div className="account-label"><strong>{user.name}</strong><span>{user.role === 'admin' ? 'Administrator' : 'Personal workspace'}</span></div>
          <button className="icon-button" onClick={logout} title="Sign out" aria-label="Sign out"><LogOut size={17} /></button>
        </div>
      </aside>
      <main className="workspace-main">
        <header className="workspace-header">
          <div><button className="icon-button menu-button" onClick={() => setSidebar(true)} aria-label="Open navigation"><Menu size={21} /></button><span>{pageLabel}</span></div>
          <div><ModelPill status={modelStatus} /><Link className="icon-button header-help" to="/knowledge" aria-label="Open knowledge explorer" title="Open knowledge explorer"><CircleHelp size={19} /></Link></div>
        </header>
        <Suspense fallback={<div className="page-content"><Skeleton /></div>}>
          <Outlet context={{ user, conversations, refresh, remove, logout, modelStatus, refreshModels }} />
        </Suspense>
      </main>
    </div>
  )
}

function App() {
  const [user, setUser] = useState(null)
  const [loaded, setLoaded] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    api.get('/auth/me', { signal: controller.signal })
      .then(({ data }) => setUser(data.user))
      .catch(() => {})
      .finally(() => { if (!controller.signal.aborted) setLoaded(true) })
    return () => controller.abort()
  }, [])
  if (!loaded) return <div className="bootstrap"><Brand /><p role="status">Loading your workspace…</p></div>

  return (
    <AuthContext.Provider value={{ user, setUser }}>
      <Routes>
        <Route path="/" element={<Landing user={user} />} />
        <Route path="/login" element={<AuthForm key="login" />} />
        <Route path="/register" element={<AuthForm key="register" register />} />
        <Route element={<Workspace />}>
          <Route path="/chat/:id?" element={<Chat />} />
          <Route path="/history" element={<History />} />
          <Route path="/knowledge" element={<Knowledge />} />
          <Route path="/models" element={<Models />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/admin" element={<Admin view="overview" />} />
          <Route path="/admin/security" element={<Admin view="security" />} />
          <Route path="/admin/evaluations" element={<Admin view="evaluations" />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AuthContext.Provider>
  )
}

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <MotionConfig reducedMotion="user">
      <BrowserRouter><App /></BrowserRouter>
      <Toaster position="bottom-right" toastOptions={{ style: { background: '#1a1a24', color: '#f8fafc', border: '1px solid #343442' } }} />
    </MotionConfig>
  </React.StrictMode>,
)
