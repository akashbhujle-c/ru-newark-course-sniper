import { useState } from 'react'
import { api } from '../api'
import { Button, Card, StatusBadge, inputCls } from './ui'

export default function Search({ meta, term, setTerm, campus, setCampus, onAdded, notify }) {
  const [q, setQ] = useState('')
  const [results, setResults] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [adding, setAdding] = useState({})
  const [expanded, setExpanded] = useState({})

  const [year, t] = term.split('-').map(Number)

  async function run(e) {
    e?.preventDefault()
    if (!q.trim()) return
    setLoading(true); setError('')
    try {
      const r = await api.search(q.trim(), year, t, campus)
      setResults(r.results)
      const exp = {}
      if (r.results.length <= 3) r.results.forEach(c => { exp[c.course_string] = true })
      setExpanded(exp)
    } catch (err) {
      setError(err.message); setResults(null)
    } finally { setLoading(false) }
  }

  async function add(index) {
    setAdding(a => ({ ...a, [index]: true }))
    try {
      const w = await api.addWatch(year, t, index, campus)
      notify(`Monitoring ${w.course_string} sec ${w.section_number} (${index}) — currently ${w.status.toUpperCase()}`)
      setResults(rs => rs?.map(c => ({ ...c, sections: c.sections.map(s => s.index === index ? { ...s, watched: true } : s) })))
      onAdded()
    } catch (err) {
      notify(err.message, true)
    } finally { setAdding(a => ({ ...a, [index]: false })) }
  }

  return (
    <Card title="Find a section">
      <form onSubmit={run} className="grid gap-3 sm:grid-cols-[minmax(0,10rem)_minmax(0,9rem)_1fr_auto]">
        <select className={inputCls} value={term} onChange={e => { setTerm(e.target.value); setResults(null) }} aria-label="Semester">
          {meta.terms.map(x => <option key={x.code} value={`${x.year}-${x.term}`}>{x.label}</option>)}
        </select>
        <select className={inputCls} value={campus} onChange={e => setCampus(e.target.value)} aria-label="Campus">
          {meta.campuses.map(c => <option key={c.code} value={c.code}>{c.label}</option>)}
        </select>
        <input className={inputCls} value={q} onChange={e => setQ(e.target.value)}
               placeholder="Course name, number (21:198:101, 101) or 5-digit index" aria-label="Search" />
        <Button type="submit" disabled={loading || !q.trim()}>{loading ? 'Searching…' : 'Search'}</Button>
      </form>

      {error && <p className="mt-3 text-sm text-scarlet">{error}</p>}
      {results && results.length === 0 && <p className="mt-4 text-sm text-neutral-500">No Newark courses match “{q}”.</p>}

      {results && results.length > 0 && (
        <ul className="mt-4 divide-y divide-neutral-200 border border-neutral-200 rounded-lg overflow-hidden">
          {results.map(c => {
            const open = expanded[c.course_string]
            return (
              <li key={c.course_string}>
                <button type="button" onClick={() => setExpanded(x => ({ ...x, [c.course_string]: !open }))}
                        className="w-full flex items-center justify-between gap-3 px-4 py-3 text-left hover:bg-neutral-50">
                  <div className="min-w-0">
                    <div className="font-mono text-xs text-scarlet font-semibold">{c.course_string}</div>
                    <div className="font-medium truncate">{c.title}</div>
                  </div>
                  <div className="shrink-0 text-xs text-neutral-600 text-right">
                    <div>{c.open_sections}/{c.sections.length} open</div>
                    <div>{c.credits ? `${c.credits} cr` : ''} {open ? '▾' : '▸'}</div>
                  </div>
                </button>
                {open && (
                  <div className="bg-neutral-50 px-2 sm:px-4 pb-3">
                    <table className="w-full text-sm">
                      <thead className="text-xs text-neutral-500 text-left">
                        <tr><th className="py-2 pr-2">Sec</th><th className="pr-2">Index</th><th className="pr-2">Status</th>
                          <th className="pr-2 hidden md:table-cell">Instructor</th><th className="pr-2 hidden lg:table-cell">Schedule</th><th /></tr>
                      </thead>
                      <tbody>
                        {c.sections.map(s => (
                          <tr key={s.index} className="border-t border-neutral-200 align-top">
                            <td className="py-2 pr-2 font-semibold">{s.section_number}</td>
                            <td className="py-2 pr-2 font-mono">{s.index}</td>
                            <td className="py-2 pr-2"><StatusBadge status={s.is_open ? 'open' : 'closed'} /></td>
                            <td className="py-2 pr-2 hidden md:table-cell">{s.instructors}</td>
                            <td className="py-2 pr-2 hidden lg:table-cell text-xs text-neutral-700">
                              {s.schedule.map((m, i) => <div key={i}>{m.text}</div>)}
                            </td>
                            <td className="py-2 text-right">
                              {s.watched
                                ? <span className="text-xs font-medium text-neutral-500">Watching ✓</span>
                                : <Button variant={s.is_open ? 'ghost' : 'primary'} className="!px-2.5 !py-1 text-xs"
                                          disabled={adding[s.index]} onClick={() => add(s.index)}>
                                    {adding[s.index] ? 'Adding…' : '+ Monitor'}
                                  </Button>}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </Card>
  )
}
