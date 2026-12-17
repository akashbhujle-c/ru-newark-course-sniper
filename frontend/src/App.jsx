import { useCallback, useEffect, useRef, useState } from 'react'
import { api, timeAgo } from './api'
import Search from './components/Search'
import Settings from './components/Settings'
import Watchlist from './components/Watchlist'
import { Card } from './components/ui'

function beep() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)()
    ;[0, 0.18, 0.36].forEach(t => {
      const o = ctx.createOscillator(), g = ctx.createGain()
      o.frequency.value = 880; o.connect(g); g.connect(ctx.destination)
      g.gain.setValueAtTime(0.2, ctx.currentTime + t); g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + t + 0.15)
      o.start(ctx.currentTime + t); o.stop(ctx.currentTime + t + 0.16)
    })
  } catch { /* audio blocked */ }
}

export default function App() {
  const [meta, setMeta] = useState(null)
  const [term, setTerm] = useState('')
  const [campus, setCampus] = useState('NK')
  const [watches, setWatches] = useState([])
  const [status, setStatus] = useState(null)
  const [events, setEvents] = useState([])
  const [toasts, setToasts] = useState([])
  const [checking, setChecking] = useState(false)
  const [fatal, setFatal] = useState('')
  const [browserPerm, setBrowserPerm] = useState(typeof Notification === 'undefined' ? 'unsupported' : Notification.permission)
  const lastEventId = useRef(null)
  const [, tick] = useState(0)

  const notify = useCallback((msg, error = false) => {
    const id = Math.random()
    setToasts(t => [...t, { id, msg, error }])
    setTimeout(() => setToasts(t => t.filter(x => x.id !== id)), error ? 7000 : 4000)
  }, [])

  const reload = useCallback(async () => {
    const [w, s] = await Promise.all([api.watches(), api.status()])
    setWatches(w); setStatus(s)
  }, [])

  const pollEvents = useCallback(async () => {
    const evs = await api.events(lastEventId.current ?? 0)
    if (!evs.length) return
    if (lastEventId.current !== null) {
      for (const e of [...evs].reverse()) {
        if (e.kind === 'opened') {
          beep()
          notify('🎯 ' + e.message)
          if (typeof Notification !== 'undefined' && Notification.permission === 'granted') {
            const n = new Notification('Seat open! — RU Course Sniper', { body: e.message, icon: '/favicon.svg', requireInteraction: true })
            n.onclick = () => window.focus()
          }
        }
      }
    }
    lastEventId.current = Math.max(lastEventId.current ?? 0, ...evs.map(e => e.id))
    setEvents(prev => [...evs, ...prev].slice(0, 100))
  }, [notify])

  useEffect(() => {
    api.meta().then(m => {
      setMeta(m); setCampus(m.campus)
      setTerm(`${m.default_term.year}-${m.default_term.term}`)
    }).catch(e => setFatal(e.message))
    reload().catch(() => {})
    pollEvents().catch(() => {})
    const a = setInterval(() => { reload().catch(() => {}); pollEvents().catch(() => {}) }, 10000)
    const b = setInterval(() => tick(x => x + 1), 1000)
    return () => { clearInterval(a); clearInterval(b) }
  }, [reload, pollEvents])

  async function checkNow() {
    setChecking(true)
    try {
      const r = await api.checkNow()
      setWatches(r.watches)
      notify(`Checked ${r.summary.checked} section(s)${r.summary.opened ? ` — ${r.summary.opened} opened!` : ''}`)
      pollEvents().catch(() => {})
    } catch (e) { notify(e.message, true) } finally { setChecking(false) }
  }

  async function requestBrowserPerm() {
    if (typeof Notification === 'undefined') return
    const p = await Notification.requestPermission()
    setBrowserPerm(p)
    if (p === 'granted') new Notification('Browser alerts enabled', { body: 'You will see a pop-up here when a seat opens.', icon: '/favicon.svg' })
  }

  const openCount = watches.filter(w => w.status === 'open').length
  const nextIn = status?.next_cycle_at ? Math.max(0, Math.round(status.next_cycle_at - Date.now() / 1000)) : null

  return (
    <div className="min-h-screen">
      <header className="bg-black text-white">
        <div className="h-1 bg-scarlet" />
        <div className="mx-auto max-w-7xl px-4 sm:px-6 py-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <img src="/favicon.svg" alt="" className="h-9 w-9" />
            <div>
              <h1 className="text-lg sm:text-xl font-bold leading-tight">Course Sniper</h1>
              <p className="text-xs text-neutral-400">Rutgers University–Newark · seat availability monitor</p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Pill ok={status?.running}>{status?.running ? 'Monitoring' : 'Monitor stopped'}</Pill>
            <Pill>Last check {status?.last_cycle_at ? timeAgo(status.last_cycle_at) : '—'}</Pill>
            {nextIn !== null && <Pill>Next in {nextIn}s</Pill>}
            <Pill>{status?.active_count ?? 0} active · {openCount} open</Pill>
            <a href="https://sims.rutgers.edu/webreg/" target="_blank" rel="noreferrer"
               className="rounded-full bg-scarlet px-3 py-1 font-semibold hover:bg-scarlet-dark">WebReg ↗</a>
          </div>
        </div>
      </header>

      {(status?.rutgers_last_error || status?.last_cycle_error) && (
        <div className="bg-amber-50 border-b border-amber-200 text-amber-900 text-sm">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 py-2">
            ⚠ Rutgers Schedule of Classes is not responding ({status.rutgers_last_error || status.last_cycle_error}). Retrying with backoff.
          </div>
        </div>
      )}

      <main className="mx-auto max-w-7xl px-4 sm:px-6 py-6 grid gap-6 lg:grid-cols-[1fr_22rem]">
        {fatal && <Card className="lg:col-span-2"><p className="text-scarlet">Cannot reach the Course Sniper server: {fatal}</p></Card>}
        <div className="lg:col-span-2 min-w-0">
          <Watchlist watches={watches} reload={reload} notify={notify} checking={checking} onCheckNow={checkNow} />
        </div>
        <div className="space-y-6 min-w-0">
          {meta && term && <Search meta={meta} term={term} setTerm={setTerm} campus={campus} setCampus={setCampus} onAdded={reload} notify={notify} />}
        </div>
        <aside className="space-y-6 min-w-0">
          {meta && <Settings notify={notify} browserPerm={browserPerm} requestBrowserPerm={requestBrowserPerm} minPoll={meta.min_poll_seconds} />}
          <Card title="Activity">
            <ul className="space-y-2 max-h-80 overflow-y-auto text-xs">
              {!events.length && <li className="text-neutral-500">Nothing yet.</li>}
              {events.map(e => (
                <li key={e.id} className="flex gap-2">
                  <span className={`mt-1 h-2 w-2 shrink-0 rounded-full ${dot(e.kind)}`} />
                  <span className="min-w-0"><span className="text-neutral-500">{timeAgo(e.created_at)}</span> · {e.message}</span>
                </li>
              ))}
            </ul>
          </Card>
          <p className="text-[11px] text-neutral-500 leading-relaxed px-1">
            Uses Rutgers’ public Schedule of Classes data. Course Sniper never logs in or registers for you — register yourself on WebReg.
            Not affiliated with Rutgers University.
          </p>
        </aside>
      </main>

      <div className="fixed bottom-4 right-4 z-50 space-y-2 w-[min(24rem,calc(100vw-2rem))]">
        {toasts.map(t => (
          <div key={t.id} className={`rounded-lg px-4 py-3 text-sm shadow-lg ${t.error ? 'bg-scarlet text-white' : 'bg-neutral-900 text-white'}`}>{t.msg}</div>
        ))}
      </div>
    </div>
  )
}

function Pill({ children, ok }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-neutral-700 px-3 py-1">
      {ok !== undefined && <span className={`h-2 w-2 rounded-full ${ok ? 'bg-emerald-400' : 'bg-scarlet'}`} />}
      {children}
    </span>
  )
}

function dot(kind) {
  return { opened: 'bg-emerald-500', closed: 'bg-neutral-800', notify: 'bg-sky-500', test: 'bg-sky-500',
    notify_error: 'bg-scarlet', error: 'bg-amber-500' }[kind] || 'bg-neutral-300'
}
