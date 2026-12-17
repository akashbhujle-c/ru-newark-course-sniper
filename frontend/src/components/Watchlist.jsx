import { useState } from 'react'
import { api, timeAgo } from '../api'
import { Button, Card, StatusBadge } from './ui'

export default function Watchlist({ watches, reload, notify, checking, onCheckNow }) {
  const [busy, setBusy] = useState({})

  async function act(id, fn, msg) {
    setBusy(b => ({ ...b, [id]: true }))
    try { await fn(); if (msg) notify(msg); await reload() } catch (e) { notify(e.message, true) }
    finally { setBusy(b => ({ ...b, [id]: false })) }
  }

  const right = (
    <Button variant="dark" className="!py-1.5 text-xs" disabled={checking || !watches.length} onClick={onCheckNow}>
      {checking ? 'Checking…' : '↻ Check now'}
    </Button>
  )

  return (
    <Card title={`Monitored sections (${watches.length})`} right={right}>
      {!watches.length && (
        <div className="text-center py-10 text-neutral-500">
          <div className="text-4xl mb-2">🎯</div>
          <p className="font-medium text-neutral-700">No sections yet</p>
          <p className="text-sm">Search above and click <b>+ Monitor</b> on a closed section.</p>
        </div>
      )}

      {/* Cards on mobile, table on desktop */}
      <div className="grid gap-3 lg:hidden">
        {watches.map(w => <WatchCard key={w.id} w={w} busy={busy[w.id]} act={act} />)}
      </div>

      {watches.length > 0 && (
        <div className="hidden lg:block overflow-x-auto -mx-5">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wide text-neutral-500 border-b border-neutral-200">
                <th className="px-5 py-2">Course</th><th className="px-2">Sec / Index</th><th className="px-2">Status</th>
                <th className="px-2">Instructor</th><th className="px-2">Schedule</th><th className="px-2">Last checked</th>
                <th className="px-2">Monitoring</th><th className="px-5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {watches.map(w => (
                <tr key={w.id} className={`border-b border-neutral-100 align-top ${w.status === 'open' ? 'bg-emerald-50' : ''}`}>
                  <td className="px-5 py-3 max-w-72">
                    <div className="font-mono text-xs font-semibold text-scarlet">{w.course_string || '—'}</div>
                    <div className="font-medium leading-snug">{w.title || 'Loading…'}</div>
                    <div className="text-xs text-neutral-500">{w.term_label} · Course {w.course_number}</div>
                  </td>
                  <td className="px-2 py-3"><div className="font-semibold">{w.section_number || '—'}</div>
                    <div className="font-mono text-xs text-neutral-600">{w.section_index}</div></td>
                  <td className="px-2 py-3"><StatusBadge status={w.status} />
                    {w.last_error && <div className="text-[11px] text-amber-700 mt-1 max-w-32" title={w.last_error}>⚠ check failed</div>}</td>
                  <td className="px-2 py-3 max-w-40">{w.instructors || 'TBA'}</td>
                  <td className="px-2 py-3 text-xs text-neutral-700">{(w.schedule || []).map((m, i) => <div key={i} className="whitespace-nowrap">{m.text}</div>)}</td>
                  <td className="px-2 py-3 text-xs whitespace-nowrap" title={w.last_checked || ''}>{timeAgo(w.last_checked)}</td>
                  <td className="px-2 py-3"><ActiveBadge active={w.active} /></td>
                  <td className="px-5 py-3"><Actions w={w} busy={busy[w.id]} act={act} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

function ActiveBadge({ active }) {
  return active
    ? <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-700"><span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />Active</span>
    : <span className="inline-flex items-center gap-1.5 text-xs font-medium text-neutral-500"><span className="h-2 w-2 rounded-full bg-neutral-400" />Paused</span>
}

function Actions({ w, busy, act }) {
  return (
    <div className="flex flex-wrap justify-end gap-1.5">
      {w.status === 'open' && (
        <a href={w.webreg_url} target="_blank" rel="noreferrer"
           className="inline-flex items-center rounded-lg bg-scarlet px-2.5 py-1 text-xs font-semibold text-white hover:bg-scarlet-dark">
          Register on WebReg ↗
        </a>
      )}
      <Button variant="ghost" className="!px-2.5 !py-1 text-xs" disabled={busy}
              onClick={() => act(w.id, () => api.setActive(w.id, !w.active), `${w.active ? 'Paused' : 'Resumed'} ${w.section_index}`)}>
        {w.active ? '❚❚ Pause' : '▶ Resume'}
      </Button>
      <Button variant="danger" className="!px-2.5 !py-1 text-xs" disabled={busy}
              onClick={() => { if (confirm(`Stop monitoring ${w.course_string} sec ${w.section_number} (${w.section_index})?`)) act(w.id, () => api.removeWatch(w.id), `Removed ${w.section_index}`) }}>
        Remove
      </Button>
    </div>
  )
}

function WatchCard({ w, busy, act }) {
  return (
    <div className={`rounded-lg border p-3 ${w.status === 'open' ? 'border-emerald-400 bg-emerald-50' : 'border-neutral-200'}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="font-mono text-xs font-semibold text-scarlet">{w.course_string} · Sec {w.section_number} · #{w.section_index}</div>
          <div className="font-medium leading-snug">{w.title || 'Loading…'}</div>
        </div>
        <StatusBadge status={w.status} />
      </div>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
        <dt className="text-neutral-500">Instructor</dt><dd>{w.instructors || 'TBA'}</dd>
        <dt className="text-neutral-500">Schedule</dt><dd>{(w.schedule || []).map((m, i) => <div key={i}>{m.text}</div>)}</dd>
        <dt className="text-neutral-500">Checked</dt><dd>{timeAgo(w.last_checked)} {w.last_error && <span className="text-amber-700">⚠ last check failed</span>}</dd>
        <dt className="text-neutral-500">Monitoring</dt><dd><ActiveBadge active={w.active} /></dd>
      </dl>
      <div className="mt-3"><Actions w={w} busy={busy} act={act} /></div>
    </div>
  )
}
