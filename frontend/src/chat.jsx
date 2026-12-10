import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useOutletContext, useParams } from 'react-router-dom'
import { ArrowDown, ArrowUp, ArrowUpRight, Atom, BookOpen, Calculator, CalendarDays, Check, ChevronDown, Copy, GraduationCap, Pencil, RotateCcw, Square, ThumbsDown, ThumbsUp, Wallet, X } from 'lucide-react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { motion } from 'motion/react'
import { toast } from 'react-hot-toast'
import { api, errorMessage, streamChat } from './api'
import { Orb } from './visuals'

const suggestions = [
  { icon: GraduationCap, label: 'Explore admissions', text: 'What are the undergraduate admission requirements?' },
  { icon: Wallet, label: 'Find program fees', text: 'What is the tuition fee for BS Computer Science?' },
  { icon: Calculator, label: 'Calculate attendance', text: 'Calculate my attendance if I attended 24 out of 30 classes.' },
  { icon: CalendarDays, label: 'Find key dates', text: 'When do Fall 2027 classes start?' },
]

function JsonDetails({ value }) {
  if (!value) return null
  if (typeof value !== 'object') return <p>{String(value)}</p>
  if (Array.isArray(value)) return <ol>{value.map((entry, index) => <li key={index}><JsonDetails value={entry} /></li>)}</ol>
  return <dl>{Object.entries(value).map(([key, entry]) => (
    <div key={key}><dt>{key.replaceAll('_', ' ')}</dt><dd><JsonDetails value={entry} /></dd></div>
  ))}</dl>
}

function Evidence({ citations, tools }) {
  return (
    <div className="evidence">
      {citations?.length > 0 && (
        <details>
          <summary><BookOpen size={15} /> Sources <span>{citations.length}</span><ChevronDown size={15} className="details-arrow" /></summary>
          <div className="evidence-body">
            {citations.map((item) => (
              <article key={item.id} className="citation">
                <strong>{item.title || item.id}</strong>
                <span>{item.id} · {item.source || 'Griphens University'}</span>
                {item.content && <p dir="auto">{item.content}</p>}
              </article>
            ))}
          </div>
        </details>
      )}
      {tools?.length > 0 && (
        <details>
          <summary><Calculator size={15} /> Calculation and tool details <ChevronDown size={15} className="details-arrow" /></summary>
          <div className="evidence-body"><JsonDetails value={tools} /></div>
        </details>
      )}
    </div>
  )
}

function AssistantMessage({ message, pending, onRegenerate }) {
  const [feedback, setFeedback] = useState(message.feedback_rating ?? null)
  const [copied, setCopied] = useState(false)

  async function copy() {
    try {
      await navigator.clipboard.writeText(message.content)
      setCopied(true)
      toast.success('Response copied')
    } catch {
      toast.error('Clipboard access is unavailable.')
    }
  }

  async function vote(rating) {
    try {
      await api.post('/messages/' + message.id + '/feedback', { rating })
      setFeedback(rating)
      toast.success('Feedback recorded')
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  return (
    <motion.article className="assistant-message" initial={{ opacity: 0, y: 5 }} animate={{ opacity: 1, y: 0 }} aria-label="Nova response">
      <span className="assistant-icon" aria-hidden="true"><Atom size={20} /></span>
      <div className="assistant-body">
        <div className="assistant-label"><strong>Nova</strong>{message.model && <span>{message.model}</span>}</div>
        {pending && !message.content ? (
          <div className="reasoning" role="status"><span /><span /><span /> Nova is preparing a response…</div>
        ) : (
          <div className={'markdown' + (pending ? ' is-streaming' : '')} dir="auto">
            <Markdown remarkPlugins={[remarkGfm]} skipHtml components={{
              img: () => null,
              a: ({ href, children }) => href?.startsWith('https://')
                ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
                : <span>{children}</span>,
            }}>{message.content || ''}</Markdown>
          </div>
        )}
        {!pending && (
          <>
            <Evidence citations={message.citations} tools={message.tools} />
            <div className="message-actions">
              <button className="icon-button" onClick={copy} title="Copy response" aria-label="Copy response">{copied ? <Check size={16} /> : <Copy size={16} />}</button>
              {message.id && (
                <>
                  <button className="icon-button" onClick={() => vote(1)} title="Helpful" aria-label="Helpful" aria-pressed={feedback === 1}><ThumbsUp size={16} /></button>
                  <button className="icon-button" onClick={() => vote(-1)} title="Unhelpful" aria-label="Unhelpful" aria-pressed={feedback === -1}><ThumbsDown size={16} /></button>
                </>
              )}
              {onRegenerate && <button className="icon-button" onClick={onRegenerate} title="Regenerate response" aria-label="Regenerate response"><RotateCcw size={16} /></button>}
              {typeof message.elapsed_ms === 'number' && <span>{message.elapsed_ms < 1000 ? Math.round(message.elapsed_ms) + ' ms' : (message.elapsed_ms / 1000).toFixed(1) + ' s'}</span>}
            </div>
          </>
        )}
      </div>
    </motion.article>
  )
}

export default function Chat() {
  const { id } = useParams()
  const { refresh, refreshModels } = useOutletContext()
  const navigate = useNavigate()
  const [messages, setMessages] = useState([])
  const [draft, setDraft] = useState('')
  const [editing, setEditing] = useState(null)
  const [inflight, setInflight] = useState(null)
  const [loading, setLoading] = useState(Boolean(id))
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [canScroll, setCanScroll] = useState(false)
  const controller = useRef(null)
  const timeline = useRef(null)
  const promptBox = useRef(null)
  const stickToBottom = useRef(true)
  const createdThread = useRef(null)

  useEffect(() => {
    const request = new AbortController()
    if (createdThread.current === id) {
      createdThread.current = null
      return () => controller.current?.abort()
    }
    setDraft('')
    setEditing(null)
    setNotice('')
    setError('')
    setMessages([])
    setInflight(null)
    setLoading(Boolean(id))
    stickToBottom.current = true
    if (id) {
      api.get('/conversations/' + id, { signal: request.signal })
        .then(({ data }) => setMessages(data.messages))
        .catch((error) => { if (!request.signal.aborted) setError(errorMessage(error)) })
        .finally(() => { if (!request.signal.aborted) setLoading(false) })
    }
    return () => {
      request.abort()
      const generation = controller.current
      controller.current = null
      generation?.abort()
    }
  }, [id])

  useEffect(() => {
    const element = timeline.current
    if (element && stickToBottom.current) element.scrollTop = element.scrollHeight
  }, [messages, inflight])

  function onScroll() {
    const element = timeline.current
    const atBottom = element.scrollHeight - element.scrollTop - element.clientHeight < 52
    stickToBottom.current = atBottom
    setCanScroll(!atBottom)
  }

  function jumpBottom() {
    const element = timeline.current
    if (element) element.scrollTo({ top: element.scrollHeight, behavior: 'instant' })
  }

  function useSuggestion(text) {
    setDraft(text)
    promptBox.current?.focus()
  }

  function editMessage(message) {
    setEditing(message)
    useSuggestion(message.content)
  }

  function cancelEdit() {
    setEditing(null)
    setDraft('')
  }

  async function send(text, replace = null) {
    const content = text.trim()
    if (!content || loading || error || controller.current) return
    const request = new AbortController()
    controller.current = request
    stickToBottom.current = true
    setNotice('')
    setDraft('')
    setEditing(null)
    setInflight({ userText: content, assistantText: '', replaceId: replace?.id })
    let threadId = id

    try {
      if (!threadId) {
        const { data } = await api.post('/conversations', { title: content.slice(0, 75) }, { signal: request.signal })
        threadId = String(data.conversation.id)
      }
      await streamChat(threadId, { message: content, ...(replace && { replace_message_id: replace.id }) }, request.signal, (event) => {
        if (event.type === 'delta') {
          setInflight((previous) => previous && { ...previous, assistantText: previous.assistantText + event.text })
        }
      })
      const { data } = await api.get('/conversations/' + threadId, { signal: request.signal })
      setMessages(data.messages)
      if (!id) {
        createdThread.current = threadId
        navigate('/chat/' + threadId, { replace: true })
      }
      refreshModels().catch(() => {})
    } catch (error) {
      if (controller.current !== request) return
      if (request.signal.aborted) {
        setNotice('Generation stopped.')
        if (threadId && id) {
          api.get('/conversations/' + threadId).then(({ data }) => {
            if (!controller.current) setMessages(data.messages)
          }).catch(() => {})
        }
      } else {
        setNotice(errorMessage(error))
      }
      setDraft((previous) => previous || content)
      if (replace) setEditing(replace)
    } finally {
      if (controller.current === request) {
        controller.current = null
        setInflight(null)
        refresh().catch(() => {})
      }
    }
  }

  const replacementIndex = inflight?.replaceId ? messages.findIndex((entry) => entry.id === inflight.replaceId) : -1
  const visible = replacementIndex < 0 ? messages : messages.slice(0, replacementIndex)
  const hasMessages = visible.length > 0 || inflight

  return (
    <div className="chat-page">
      <div className="chat-scroll" ref={timeline} onScroll={onScroll}>
        {loading ? <div className="chat-thread" role="status" aria-label="Loading conversation"><div className="skeleton" /><div className="skeleton skeleton-short" /><div className="skeleton" /></div>
          : error ? <div className="chat-thread"><p className="form-error" role="alert">{error}</p><Link to="/chat">Start a new conversation</Link></div>
            : !hasMessages ? (
              <motion.section className="chat-welcome" initial={{ opacity: 0, y: 9 }} animate={{ opacity: 1, y: 0 }}>
                <Orb />
                <h1>Ask Nova anything.</h1>
                <p>Your AI assistant for Griphens University.</p>
                <div className="suggestion-grid" aria-label="Suggested questions">
                  {suggestions.map(({ icon: Icon, label, text }) => (
                    <button key={label} type="button" className="suggestion" onClick={() => useSuggestion(text)}>
                      <Icon size={18} /><span>{label}</span><ArrowUpRight size={14} className="suggestion-arrow" />
                    </button>
                  ))}
                </div>
              </motion.section>
            ) : (
              <div className="chat-thread">
                {visible.map((message, index) => {
                  if (message.role === 'user') {
                    return <article className="user-message" key={message.id} aria-label="Your message"><div dir="auto">{message.content}</div><button disabled={Boolean(inflight)} className="icon-button" aria-label="Edit message" title="Edit message" onClick={() => editMessage(message)}><Pencil size={15} /></button></article>
                  }
                  const previous = visible[index - 1]
                  return <AssistantMessage key={message.id} message={message} onRegenerate={!inflight && previous?.role === 'user' ? () => send(previous.content, previous) : null} />
                })}
                {inflight && (
                  <>
                    <article className="user-message" aria-label="Your message"><div dir="auto">{inflight.userText}</div></article>
                    <AssistantMessage message={{ content: inflight.assistantText }} pending />
                  </>
                )}
              </div>
            )}
      </div>
      <div className="composer-area">
        {hasMessages && canScroll && <button className="icon-button jump-button" aria-label="Jump to latest message" onClick={jumpBottom}><ArrowDown size={18} /></button>}
        <form className="composer" onSubmit={(event) => { event.preventDefault(); send(draft, editing) }}>
          {editing && <div className="edit-banner"><span><Pencil size={14} /> Editing this turn replaces later messages.</span><button type="button" className="icon-button" aria-label="Cancel edit" onClick={cancelEdit}><X size={16} /></button></div>}
          <div className="composer-row">
            <textarea
              ref={promptBox}
              placeholder="Message Nova…"
              aria-label="Message Nova"
              value={draft}
              dir="auto"
              maxLength={4000}
              rows={2}
              disabled={loading || Boolean(error)}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault()
                  event.currentTarget.form.requestSubmit()
                }
              }}
            />
            {inflight
              ? <button type="button" className="send-button" aria-label="Stop generation" title="Stop generation" onClick={() => controller.current?.abort()}><Square fill="currentColor" size={15} /></button>
              : <button className="send-button" disabled={!draft.trim() || loading || Boolean(error)} title="Send message" aria-label="Send message"><ArrowUp size={22} strokeWidth={2.4} /></button>}
          </div>
        </form>
        {notice ? <p className="composer-note" role="status">{notice}</p> : <p className="composer-note">Griphens University records are synthetic. Verify important details with the cited source.</p>}
      </div>
    </div>
  )
}
