import { useEffect, useState } from 'react'
import { Navigate, useOutletContext } from 'react-router-dom'
import { Activity, CheckCircle2, Clock3, Database, FileSearch, RefreshCw, Shield, ShieldAlert } from 'lucide-react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useReducedMotion } from 'motion/react'
import { toast } from 'react-hot-toast'
import { api, errorMessage } from './api'
import { DateTime, Page, Skeleton } from './pages'

const metricLabels = {
  supported_accuracy: 'Supported accuracy',
  unsupported_rejection: 'Unsupported rejection',
  false_answer_rate: 'False-answer rate',
  citation_accuracy: 'Citation accuracy',
  p50_ms: 'Median latency',
  p95_ms: '95th percentile latency',
}

const tooltipStyle = { background: '#161621', border: '1px solid #30303b', borderRadius: 10, color: '#f8fafc' }

function Table({ headers, rows, empty }) {
  if (!rows.length) return <div className="empty-panel">{empty}</div>
  return (
    <div className="table-wrap">
      <table>
        <thead><tr>{headers.map((header) => <th key={header} scope="col">{header}</th>)}</tr></thead>
        <tbody>{rows.map((row, index) => <tr key={index}>{row.map((cell, index) => <td key={index}>{cell}</td>)}</tr>)}</tbody>
      </table>
    </div>
  )
}

function EvaluationCharts({ evaluations }) {
  const reducedMotion = useReducedMotion()
  if (!evaluations.length) return <div className="empty-panel">No evaluation runs have been recorded.</div>
  return evaluations.map((run, index) => {
    const metrics = run.metrics?.metrics || run.metrics || {}
    const rates = Object.entries(metrics)
      .filter(([key, value]) => metricLabels[key] && !key.endsWith('_ms') && typeof value === 'number')
      .map(([key, value]) => ({ name: metricLabels[key], rate: Math.round(value * 1000) / 10 }))
    return (
      <section className="panel dashboard-panel" key={run.id ?? index}>
        <div className="panel-header"><span><CheckCircle2 size={18} /> {run.name}</span><DateTime value={run.created_at} /></div>
        <p className="form-hint">{run.metrics?.evaluated ?? '—'} evaluated · {run.metrics?.split || 'Unspecified split'}{typeof metrics.p50_ms === 'number' && ' · ' + metrics.p50_ms + ' ms median'}</p>
        {!!rates.length && (
          <>
            <div className="chart" aria-hidden="true">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={rates} margin={{ top: 12, right: 12, bottom: 0, left: 0 }}>
                  <CartesianGrid vertical={false} stroke="#ffffff12" /><XAxis dataKey="name" tick={{ fill: '#94a3b8', fontSize: 12 }} /><YAxis domain={[0, 100]} unit="%" tick={{ fill: '#94a3b8', fontSize: 12 }} /><Tooltip contentStyle={tooltipStyle} formatter={(value) => [value + '%', 'Rate']} /><Bar dataKey="rate" fill="#e53a55" radius={[5, 5, 0, 0]} maxBarSize={70} isAnimationActive={!reducedMotion} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="metric-values">{rates.map(({ name, rate }) => <span key={name}>{name} <strong>{rate}%</strong></span>)}</div>
          </>
        )}
      </section>
    )
  })
}

function ProposalForm({ action, busy }) {
  const [kind, setKind] = useState('knowledge')
  const [payload, setPayload] = useState('')
  const [error, setError] = useState('')
  async function submit(event) {
    event.preventDefault()
    setError('')
    try {
      const parsed = JSON.parse(payload)
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new TypeError('Enter a JSON object.')
      if (await action('/admin/proposals', { kind, payload: parsed })) setPayload('')
    } catch (error) {
      setError(error.message)
    }
  }
  const placeholder = kind === 'knowledge'
    ? '{"id":"GU-1001","category":"Library","subcategory":"Services","title":"New service","content":"…","keywords":"…","values":{},"conditions":"…","source":"…","effective_date":"2027-01-01","synthetic":true}'
    : '{"question":"…","answer":"…"}'
  return (
    <form className="proposal-form" onSubmit={submit}>
      <label>Proposal type<select value={kind} onChange={(event) => setKind(event.target.value)}><option value="knowledge">Knowledge record</option><option value="training">Training example</option></select></label>
      <label>Proposal JSON<textarea rows={4} maxLength={12000} required value={payload} placeholder={placeholder} onChange={(event) => setPayload(event.target.value)} /></label>
      {error && <p className="form-error" role="alert">{error}</p>}
      <button className="small-button" disabled={busy}>Submit for review</button>
    </form>
  )
}

function UsageChart({ usage }) {
  const reducedMotion = useReducedMotion()
  if (!usage.length) return <div className="empty-panel">No model requests are recorded yet.</div>
  const dates = Object.groupBy(usage, (entry) => entry.date)
  const totals = Object.entries(dates).sort(([left], [right]) => left.localeCompare(right)).map(([date, entries]) => ({ date, requests: entries.reduce((total, entry) => total + entry.requests, 0) }))
  return (
    <>
      <div className="chart" aria-hidden="true">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={totals} margin={{ top: 12, right: 10, bottom: 0, left: 0 }}>
            <defs><linearGradient id="usage-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#ff1744" stopOpacity={.35} /><stop offset="100%" stopColor="#ff1744" stopOpacity={0} /></linearGradient></defs>
            <CartesianGrid vertical={false} stroke="#ffffff12" /><XAxis dataKey="date" tick={{ fill: '#94a3b8', fontSize: 12 }} /><YAxis allowDecimals={false} tick={{ fill: '#94a3b8', fontSize: 12 }} /><Tooltip contentStyle={tooltipStyle} /><Area dataKey="requests" name="Requests" stroke="#fd4c68" fill="url(#usage-fill)" isAnimationActive={!reducedMotion} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <p className="form-hint">Requests from {totals[0].date} through {totals.at(-1).date} · {totals.reduce((sum, item) => sum + item.requests, 0)} total</p>
    </>
  )
}

function Overview({ data, action, busy }) {
  const [rollbackId, setRollbackId] = useState('')
  const [rollbackVersion, setRollbackVersion] = useState(1)
  const [versions, setVersions] = useState(null)
  const [versionsBusy, setVersionsBusy] = useState(false)

  async function fetchVersions() {
    const id = rollbackId.trim()
    if (!id) return
    setVersionsBusy(true)
    try {
      const { data } = await api.get('/admin/knowledge/' + encodeURIComponent(id) + '/versions')
      setVersions({ id, records: data.versions })
    } catch (error) {
      toast.error(errorMessage(error))
    } finally {
      setVersionsBusy(false)
    }
  }
  return (
    <>
      <div className="count-grid">
        {Object.entries(data.counts).map(([key, count]) => <div className="panel count-card" key={key}><span>{key.replaceAll('_', ' ')}</span><strong>{count.toLocaleString()}</strong></div>)}
      </div>
      <section className="panel dashboard-panel"><div className="panel-header"><span><Activity size={18} /> AI usage</span></div><UsageChart usage={data.usage} /></section>
      <section className="panel dashboard-panel">
        <div className="panel-header"><span><FileSearch size={18} /> Knowledge gaps</span></div>
        <Table headers={['Question', 'Outcome', 'Recorded']} empty="No knowledge gaps are recorded." rows={data.gaps.map((gap) => [gap.question, gap.status, <DateTime value={gap.created_at} />])} />
      </section>
      <section className="panel dashboard-panel">
        <div className="panel-header"><span><CheckCircle2 size={18} /> Response feedback</span></div>
        <Table headers={['Message ID', 'Rating', 'Comment', 'Recorded']} empty="No response feedback is recorded." rows={(data.feedback || []).map((item) => [item.message_id, item.rating === 1 ? 'Helpful' : 'Unhelpful', item.comment || '—', <DateTime value={item.updated_at} />])} />
      </section>
      <section className="panel dashboard-panel">
        <div className="panel-header"><span><Database size={18} /> Learning proposals</span></div>
        <ProposalForm action={action} busy={busy} />
        <Table headers={['Type', 'Proposal', 'Status', 'Review']} empty="No proposals are waiting for review." rows={data.proposals.map((proposal) => [
          proposal.kind, <details><summary>{proposal.payload.title || proposal.payload.question || 'View proposal'}</summary><pre className="proposal-payload">{JSON.stringify(proposal.payload, null, 2)}</pre></details>,
          proposal.status, proposal.status === 'pending'
            ? <div className="review-actions"><button className="secondary-button" disabled={busy} onClick={() => action('/admin/proposals/' + proposal.id + '/approve')}>Approve</button><button className="secondary-button" disabled={busy} onClick={() => action('/admin/proposals/' + proposal.id + '/reject')}>Reject</button></div>
            : <DateTime value={proposal.reviewed_at} />,
        ])} />
      </section>
      <section className="panel dashboard-panel">
        <div className="panel-header"><span><Database size={18} /> Knowledge index</span></div>
        {data.knowledge_index_stale && <p className="form-error">The knowledge index requires a refresh.</p>}
        <button className="secondary-button" disabled={busy} onClick={() => action('/admin/reindex')}><RefreshCw size={16} /> Reindex knowledge</button>
        <form className="rollback-form" onSubmit={async (event) => {
          event.preventDefault()
          if (window.confirm('Restore the selected knowledge record to this version?')) {
            if (await action('/admin/knowledge/' + encodeURIComponent(rollbackId.trim()) + '/rollback', { version: Number(rollbackVersion) })) fetchVersions()
          }
        }}>
          <label>Knowledge ID<input value={rollbackId} maxLength={40} required onChange={(event) => setRollbackId(event.target.value)} /></label>
          <label>Version<input type="number" min="1" step="1" value={rollbackVersion} required onChange={(event) => setRollbackVersion(event.target.value)} /></label>
          <button type="button" className="secondary-button" disabled={versionsBusy || !rollbackId.trim()} onClick={fetchVersions}>View versions</button>
          <button className="secondary-button" disabled={busy}>Restore version</button>
        </form>
        {versions?.id === rollbackId.trim() && (
          <Table headers={['Version', 'Record', 'Recorded']} empty="No versions were found for this knowledge ID." rows={versions.records.map((row) => [
            row.version, <details><summary>{row.payload.title}</summary><p>{row.payload.content}</p></details>, <DateTime value={row.created_at} />,
          ])} />
        )}
      </section>
      <section className="panel dashboard-panel"><div className="panel-header"><span><Clock3 size={18} /> Administrative activity</span></div>
        <Table headers={['Action', 'Target', 'Recorded']} empty="No administrative changes are recorded." rows={data.activity.map((item) => [item.action, item.target, <DateTime value={item.created_at} />])} />
      </section>
    </>
  )
}

const adminPages = {
  overview: ['Admin dashboard', 'Review usage, knowledge gaps, and proposals.'],
  security: ['Security monitoring', 'Review the application’s defensive security events.'],
  evaluations: ['Evaluation dashboard', 'Inspect measured retrieval and answer quality from recorded runs.'],
}

export default function Admin({ view }) {
  const { user } = useOutletContext()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [reload, setReload] = useState(0)
  useEffect(() => {
    if (user.role !== 'admin') return
    const controller = new AbortController()
    setError('')
    api.get('/admin/overview', { signal: controller.signal }).then(({ data }) => setData(data)).catch((error) => {
      if (!controller.signal.aborted) setError(errorMessage(error))
    })
    return () => controller.abort()
  }, [user.role, reload])
  if (user.role !== 'admin') return <Navigate to="/chat" replace />

  async function action(path, payload) {
    setBusy(true)
    try {
      await api.post(path, payload, { timeout: 120000 })
      toast.success('Change recorded')
      setReload((revision) => revision + 1)
      return true
    } catch (error) {
      toast.error(errorMessage(error))
      return false
    } finally {
      setBusy(false)
    }
  }
  const [heading, description] = adminPages[view]
  return (
    <Page heading={heading} description={description} action={<button className="secondary-button" onClick={() => setReload((revision) => revision + 1)}><RefreshCw size={16} /> Refresh</button>}>
      {error ? <p className="form-error" role="alert">{error}</p> : !data ? <Skeleton /> : view === 'evaluations' ? (
        <EvaluationCharts evaluations={data.evaluations} />
      ) : view === 'security' ? (
        <section className="panel dashboard-panel">
          <div className="panel-header"><span><ShieldAlert size={18} /> Event log</span><span><Shield size={15} /> {data.counts.security_events} recorded</span></div>
          <Table headers={['Event', 'User ID', 'Recorded']} empty="No security events are recorded." rows={data.events.map((item) => [item.kind, item.user_id ?? 'Anonymous', <DateTime value={item.created_at} />])} />
        </section>
      ) : <Overview data={data} action={action} busy={busy} />}
    </Page>
  )
}
