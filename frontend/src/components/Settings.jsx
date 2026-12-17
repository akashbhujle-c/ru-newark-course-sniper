import { useEffect, useState } from 'react'
import { api } from '../api'
import { Button, Card, Field, Toggle, inputCls } from './ui'

const CHANNEL_INFO = {
  email: { label: 'Email', env: 'SMTP_HOST, SMTP_USERNAME, SMTP_PASSWORD, SMTP_FROM' },
  discord: { label: 'Discord webhook', env: 'DISCORD_WEBHOOK_URL' },
  telegram: { label: 'Telegram', env: 'TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID' },
  desktop: { label: 'Desktop', env: 'DESKTOP_NOTIFICATIONS=true (local only)' },
  sms: { label: 'SMS (Twilio)', env: 'TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER' },
}

export default function Settings({ notify, browserPerm, requestBrowserPerm, minPoll }) {
  const [prefs, setPrefs] = useState(null)
  const [configured, setConfigured] = useState({})
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [results, setResults] = useState(null)

  useEffect(() => { api.prefs().then(r => { setPrefs(r.preferences); setConfigured(r.configured_channels) }).catch(e => notify(e.message, true)) }, [])

  if (!prefs) return <Card title="Notifications"><p className="text-sm text-neutral-500">Loading…</p></Card>

  const set = (k, v) => setPrefs(p => ({ ...p, [k]: v }))
  const setCh = (k, v) => setPrefs(p => ({ ...p, channels: { ...p.channels, [k]: v } }))

  async function save() {
    setSaving(true)
    try {
      const r = await api.savePrefs({ ...prefs, poll_seconds: Number(prefs.poll_seconds) || null })
      setPrefs(r.preferences); setConfigured(r.configured_channels); notify('Settings saved')
      return true
    } catch (e) { notify(e.message, true); return false } finally { setSaving(false) }
  }

  async function test() {
    if (!(await save())) return
    setTesting(true); setResults(null)
    try { const r = await api.testNotify(); setResults(r.results) }
    catch (e) { notify(e.message, true) } finally { setTesting(false) }
  }

  return (
    <Card title="Notifications">
      <div className="space-y-3">
        {Object.entries(CHANNEL_INFO).map(([k, info]) => (
          <div key={k} className="rounded-lg border border-neutral-200 p-3">
            <div className="flex items-center justify-between gap-2">
              <Toggle checked={!!prefs.channels[k]} onChange={v => setCh(k, v)} label={<b>{info.label}</b>} />
              <span className={`text-[11px] font-semibold rounded px-1.5 py-0.5 ${configured[k] ? 'bg-emerald-100 text-emerald-800' : 'bg-neutral-100 text-neutral-500'}`}>
                {configured[k] ? 'configured' : (k === 'email' ? 'not set up' : 'needs .env')}
              </span>
            </div>
            {k !== 'email' && !configured[k] && prefs.channels[k] && <p className="mt-1 text-xs text-amber-700">Set {info.env} in your .env file and restart.</p>}
            {k === 'email' && (
              <>
                <EmailSender configured={configured.email} notify={notify}
                             onDone={r => { setConfigured(c => ({ ...c, email: true })); setCh('email', true) }} />
                {prefs.channels.email && (
                  <Field label="Send alerts to">
                    <input className={inputCls} type="email" placeholder="you@scarletmail.rutgers.edu"
                           value={prefs.email_to || ''} onChange={e => set('email_to', e.target.value)} />
                  </Field>
                )}
              </>
            )}
            {k === 'sms' && prefs.channels.sms && (
              <input className={`${inputCls} mt-2`} type="tel" placeholder="+19735551234"
                     value={prefs.sms_to || ''} onChange={e => set('sms_to', e.target.value)} />
            )}
            {results?.[k] && (
              <p className={`mt-2 text-xs ${results[k].ok ? 'text-emerald-700' : 'text-scarlet'}`}>
                {results[k].ok ? '✔ ' : '✘ '}{results[k].detail}
              </p>
            )}
          </div>
        ))}

        <div className="rounded-lg border border-neutral-200 p-3">
          <div className="flex items-center justify-between gap-2">
            <b className="text-sm">Browser alerts (this tab)</b>
            {browserPerm === 'granted'
              ? <span className="text-[11px] font-semibold rounded px-1.5 py-0.5 bg-emerald-100 text-emerald-800">on</span>
              : <Button variant="ghost" className="!px-2 !py-1 text-xs" onClick={requestBrowserPerm} disabled={browserPerm === 'denied' || browserPerm === 'unsupported'}>
                  {browserPerm === 'denied' ? 'Blocked in browser' : 'Enable'}
                </Button>}
          </div>
          <p className="mt-1 text-xs text-neutral-500">Pop-up + sound while the dashboard is open.</p>
        </div>

        <Field label="Check every (seconds)" hint={`Minimum ${minPoll}s — Rutgers refreshes open-seat data every 30s, so faster polling gains nothing.`}>
          <input className={inputCls} type="number" min={minPoll} max={3600} step={5}
                 value={prefs.poll_seconds ?? ''} placeholder="60" onChange={e => set('poll_seconds', e.target.value)} />
        </Field>
        <Toggle checked={!!prefs.notify_if_open_on_add} onChange={v => set('notify_if_open_on_add', v)} label="Alert if a section is already open when added" />
        <Toggle checked={!!prefs.notify_on_close} onChange={v => set('notify_on_close', v)} label="Also alert when a seat closes again" />

        <div className="flex gap-2 pt-1">
          <Button onClick={save} disabled={saving} variant="dark" className="flex-1">{saving ? 'Saving…' : 'Save'}</Button>
          <Button onClick={test} disabled={testing} className="flex-1">{testing ? 'Sending…' : 'Send test'}</Button>
        </div>
      </div>
    </Card>
  )
}

function EmailSender({ configured, notify, onDone }) {
  const [info, setInfo] = useState(null)
  const [open, setOpen] = useState(false)
  const [gmail, setGmail] = useState('')
  const [pw, setPw] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { fetch('/api/email-setup').then(r => r.json()).then(setInfo).catch(() => {}) }, [configured])

  async function save(e) {
    e.preventDefault(); setBusy(true); setErr('')
    try {
      const r = await fetch('/api/email-setup', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ gmail, app_password: pw }) })
      const d = await r.json()
      if (!r.ok) throw new Error(d.detail || `HTTP ${r.status}`)
      setPw(''); setOpen(false); setInfo({ configured: true, sender: d.sender })
      notify(`Email sender saved: ${d.sender}`); onDone(d)
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  if (configured && !open) return (
    <p className="mt-2 text-xs text-neutral-600">Sending from <b>{info?.sender || '…'}</b>{' '}
      <button type="button" className="text-scarlet underline" onClick={() => setOpen(true)}>change</button></p>
  )
  if (!open) return (
    <Button variant="ghost" className="mt-2 w-full text-xs" onClick={() => setOpen(true)}>Set up email sending (Gmail)</Button>
  )
  return (
    <form onSubmit={save} className="mt-2 space-y-2 rounded-md bg-neutral-50 p-3">
      <p className="text-xs text-neutral-600">
        Get a 16-letter App Password at{' '}
        <a className="text-scarlet underline" href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">
          myaccount.google.com/apppasswords</a> (needs 2-Step Verification). It is saved only in your private .env file.
      </p>
      <input className={inputCls} type="email" required placeholder="Gmail address that sends alerts" autoComplete="off"
             value={gmail} onChange={e => setGmail(e.target.value)} aria-label="Sender Gmail address" />
      <input className={inputCls} type="password" required placeholder="16-letter App Password" autoComplete="new-password"
             value={pw} onChange={e => setPw(e.target.value)} aria-label="Gmail App Password" />
      {err && <p className="text-xs text-scarlet">{err}</p>}
      <div className="flex gap-2">
        <Button type="submit" className="flex-1 text-xs" disabled={busy}>{busy ? 'Checking with Google…' : 'Save sender'}</Button>
        <Button type="button" variant="ghost" className="text-xs" onClick={() => setOpen(false)}>Cancel</Button>
      </div>
    </form>
  )
}
