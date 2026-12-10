import { Atom, ArrowUpRight, GraduationCap, LibraryBig, MessageSquare, ShieldCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import { motion } from 'motion/react'

export function Brand() {
  return <span className="brand"><span className="brand-mark"><Atom size={22} strokeWidth={1.7} /></span><span>griphens<span className="brand-accent">nova</span></span></span>
}

const particles = [
  [12, 34, 2], [18, 75, 1], [22, 15, 1], [25, 53, 2], [32, 82, 1], [39, 18, 1],
  [47, 11, 2], [53, 89, 1], [61, 18, 1], [68, 80, 2], [72, 12, 1], [74, 61, 2],
  [80, 33, 1], [86, 59, 2], [89, 19, 1], [93, 71, 1], [9, 64, 1], [95, 43, 1],
]

export function Orb({ large = false }) {
  return (
    <div className={large ? 'orb-scene orb-large' : 'orb-scene'} aria-hidden="true">
      <div className="orb-halo" />
      <div className="orb-guide guide-one" />
      <div className="orb-guide guide-two" />
      <div className="orb-guide guide-three" />
      <div className="orb-sphere"><div className="orb-core" /><div className="orb-texture" /></div>
      <div className="orb-orbit orbit-one"><i /></div>
      <div className="orb-orbit orbit-two"><i /></div>
      <div className="orb-orbit orbit-three" />
      {particles.map(([x, y, radius], index) => (
        <span className="particle" key={index} style={{ left: x + '%', top: y + '%', '--size': radius + 'px', '--delay': (index % 6) * -.75 + 's' }} />
      ))}
    </div>
  )
}

export function ModelPill({ status }) {
  const active = status?.active_model ?? status?.active ?? status?.model
  const cloud = status?.mode === 'online' || status?.mode === 'gemini' || (typeof active === 'string' && /gemini/i.test(active))
  const local = status?.offline || status?.mode === 'local' || (typeof active === 'string' && /qwen/i.test(active))
  const label = !status ? 'Checking models' : cloud ? 'Cloud model' : local ? 'Local model' : 'Knowledge mode'
  return <span className={'status-pill' + (!status ? ' waiting' : '')} title={typeof active === 'string' ? active : undefined}><span />{label}</span>
}

export function Landing({ user }) {
  const start = user ? '/chat' : '/register'
  return (
    <main className="landing">
      <header className="landing-header">
        <Link to="/" aria-label="Griphens Nova home"><Brand /></Link>
        <nav aria-label="Welcome navigation">
          <Link className="quiet-link" to={user ? '/chat' : '/login'}>{user ? 'Workspace' : 'Sign in'}</Link>
          <Link className="small-button" to={start}>Launch Nova <ArrowUpRight size={15} /></Link>
        </nav>
      </header>
      <div className="landing-grid">
        <motion.div className="landing-copy" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: .45 }}>
          <p className="eyebrow"><span /> GRIPHENS UNIVERSITY</p>
          <h1>Your campus.<br />A <em>conversation</em> away.</h1>
          <p>Explore university policies, plan your semester, and get answers in English, Urdu, or Roman Urdu.</p>
          <Link className="primary-button" to={start}>Start a conversation <ArrowUpRight size={19} /></Link>
        </motion.div>
        <Orb large />
      </div>
      <div className="landing-features">
        <span><MessageSquare /> Multilingual conversations</span>
        <span><LibraryBig /> Cited university records</span>
        <span><GraduationCap /> Academic calculations</span>
        <span><ShieldCheck /> Private chat workspace</span>
      </div>
      <footer>Griphens University is a fictional institution. University records are synthetic.</footer>
    </main>
  )
}
