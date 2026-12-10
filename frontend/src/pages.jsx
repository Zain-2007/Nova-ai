import { useEffect, useState } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import { Activity, ArrowLeft, ArrowRight, Atom, ChevronRight, LogOut, RefreshCw, Search, Users } from 'lucide-react'
import { motion } from 'motion/react'
import { api, errorMessage } from './api'
import { ModelPill } from './visuals'

export function Page({ heading, description, action, children }) {
  return (
    <div className="page-scroll">
      <motion.section className="page-content" initial={{ opacity: 0, y: 7 }} animate={{ opacity: 1, y: 0 }}>
        <div className="page-heading">
          <div><h1>{heading}</h1><p>{description}</p></div>
          {action}
        </div>
        {children}
      </motion.section>
    </div>
  )
}

export function Skeleton() {
  return <div className="loading-list" role="status" aria-label="Loading"><div className="skeleton" /><div className="skeleton skeleton-short" /><div className="skeleton" /></div>
}

export function DateTime({ value }) {
  if (!value) return <span>—</span>
  const date = new Date(value)
  return <time dateTime={value}>{Number.isNaN(date.valueOf()) ? value : date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}</time>
}

export function History() {
  const { conversations, remove } = useOutletContext()
  const [search, setSearch] = useState('')
  const filtered = conversations.filter((item) => item.title.toLowerCase().includes(search.toLowerCase()))
  return (
    <Page heading="Conversation history" description="Find and continue your saved conversations." action={<Link className="small-button" to="/chat">New chat <ArrowRight size={16} /></Link>}>
      <label className="filter-box"><Search size={18} /><input placeholder="Search conversations" aria-label="Search saved conversations" value={search} onChange={(event) => setSearch(event.target.value)} /></label>
      <div className="stack">
        {filtered.map((item) => (
          <div className="panel history-card" key={item.id}>
            <Link to={'/chat/' + item.id}><strong>{item.title}</strong><span><DateTime value={item.updated_at || item.created_at} /></span></Link>
            <button className="secondary-button" onClick={() => remove(item.id)}>Delete</button>
          </div>
        ))}
        {!filtered.length && <div className="empty-panel">{search ? 'No conversations match your search.' : 'Start a conversation to see it here.'}</div>}
      </div>
    </Page>
  )
}

function KnowledgeRecord({ record }) {
  let values = record.values
  if (typeof values === 'string') {
    try { values = JSON.parse(values) } catch { values = {} }
  }
  return (
    <article className="panel knowledge-card">
      <div className="record-label"><span>{record.category}</span><span>{record.id}</span></div>
      <h2>{record.title}</h2>
      <p dir="auto">{record.content}</p>
      <details>
        <summary>Record details <ChevronRight size={15} /></summary>
        <dl>
          {record.subcategory && <div><dt>Subcategory</dt><dd>{record.subcategory}</dd></div>}
          {record.conditions && <div><dt>Conditions</dt><dd>{record.conditions}</dd></div>}
          {record.effective_date && <div><dt>Effective date</dt><dd>{record.effective_date}</dd></div>}
          <div><dt>Source</dt><dd>{record.source}</dd></div>
          {values && Object.entries(values).map(([key, value]) => <div key={key}><dt>{key.replaceAll('_', ' ')}</dt><dd>{typeof value === 'object' ? JSON.stringify(value) : String(value)}</dd></div>)}
        </dl>
      </details>
    </article>
  )
}

export function Knowledge() {
  const [input, setInput] = useState('')
  const [query, setQuery] = useState('')
  const [offset, setOffset] = useState(0)
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const limit = 12
  useEffect(() => {
    const controller = new AbortController()
    setData(null)
    setError('')
    api.get('/knowledge', { params: { q: query, offset, limit }, signal: controller.signal }).then(({ data }) => setData(data)).catch((error) => {
      if (!controller.signal.aborted) setError(errorMessage(error))
    })
    return () => controller.abort()
  }, [query, offset])
  return (
    <Page heading="Knowledge explorer" description="Browse the synthetic university records Nova uses as evidence.">
      <form className="search-bar" onSubmit={(event) => { event.preventDefault(); setOffset(0); setQuery(input.trim()) }}>
        <label className="filter-box"><Search size={18} /><input placeholder="Search university records" aria-label="Search university records" value={input} maxLength={180} onChange={(event) => setInput(event.target.value)} /></label>
        <button className="small-button">Search</button>
      </form>
      {error ? <p className="form-error" role="alert">{error}</p> : !data ? <Skeleton /> : (
        <>
          <p className="results-count">{data.total.toLocaleString()} records{query && (' for “' + query + '”')}</p>
          <div className="knowledge-grid">{data.records.map((record) => <KnowledgeRecord key={record.id} record={record} />)}</div>
          {!data.records.length && <div className="empty-panel">Try searching for a program, policy, or service.</div>}
          {data.total > limit && <div className="pagination">
            <button className="secondary-button" disabled={offset === 0} onClick={() => setOffset(offset - limit)}><ArrowLeft size={16} /> Previous</button>
            <span>{offset + 1}–{Math.min(offset + limit, data.total)} of {data.total}</span>
            <button className="secondary-button" disabled={offset + limit >= data.total} onClick={() => setOffset(offset + limit)}>Next <ArrowRight size={16} /></button>
          </div>}
        </>
      )}
    </Page>
  )
}

function StatusValue({ value }) {
  if (typeof value === 'boolean') return value ? 'Available' : 'Unavailable'
  if (value === null || value === '') return '—'
  if (typeof value === 'object') return <pre>{JSON.stringify(value, null, 2)}</pre>
  return String(value)
}

export function Models() {
  const { modelStatus, refreshModels } = useOutletContext()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function refresh() {
    setBusy(true)
    setError('')
    try { await refreshModels() } catch (error) { setError(errorMessage(error)) } finally { setBusy(false) }
  }

  return (
    <Page heading="Model status" description="Check the reasoning and retrieval services available to Nova." action={<button className="secondary-button" disabled={busy} onClick={refresh}><RefreshCw size={16} /> Refresh</button>}>
      {error && <p className="form-error" role="alert">{error}</p>}
      {!modelStatus && !error ? <Skeleton /> : modelStatus && (
        <section className="panel status-panel">
          <div className="panel-header"><span><Activity size={20} /> Runtime</span><ModelPill status={modelStatus} /></div>
          <dl>{Object.entries(modelStatus).map(([key, value]) => <div key={key}><dt>{key.replaceAll('_', ' ')}</dt><dd><StatusValue value={value} /></dd></div>)}</dl>
        </section>
      )}
    </Page>
  )
}

export function SettingsPage() {
  const { user, logout } = useOutletContext()
  const [compact, setCompact] = useState(() => localStorage.getItem('nova-compact') === 'true')
  useEffect(() => {
    document.documentElement.dataset.compact = String(compact)
    localStorage.setItem('nova-compact', String(compact))
  }, [compact])
  return (
    <Page heading="Settings" description="Manage your workspace preferences and session.">
      <section className="panel status-panel">
        <div className="panel-header"><span><Users size={19} /> Account</span></div>
        <dl><div><dt>Name</dt><dd>{user.name}</dd></div><div><dt>Email</dt><dd>{user.email}</dd></div><div><dt>Role</dt><dd>{user.role}</dd></div></dl>
        <button className="secondary-button" onClick={logout}><LogOut size={16} /> Sign out</button>
      </section>
      <section className="panel status-panel">
        <div className="panel-header"><span><Atom size={19} /> Chat display</span></div>
        <label className="toggle-label"><input type="checkbox" checked={compact} onChange={(event) => setCompact(event.target.checked)} /> Compact message spacing</label>
        <p className="form-hint">Nova follows your system’s reduced-motion preference.</p>
      </section>
    </Page>
  )
}

