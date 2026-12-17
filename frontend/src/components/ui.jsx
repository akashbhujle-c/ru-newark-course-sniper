export function Card({ title, right, children, className = '' }) {
  return (
    <section className={`bg-white rounded-xl border border-neutral-200 shadow-sm ${className}`}>
      {title && (
        <header className="flex items-center justify-between gap-3 px-4 sm:px-5 py-3 border-b border-neutral-200">
          <h2 className="font-semibold text-neutral-900">{title}</h2>
          {right}
        </header>
      )}
      <div className="p-4 sm:p-5">{children}</div>
    </section>
  )
}

export function Button({ variant = 'primary', className = '', ...props }) {
  const styles = {
    primary: 'bg-scarlet text-white hover:bg-scarlet-dark disabled:bg-neutral-300',
    dark: 'bg-neutral-900 text-white hover:bg-black disabled:bg-neutral-300',
    ghost: 'bg-white text-neutral-800 border border-neutral-300 hover:bg-neutral-50 disabled:text-neutral-400',
    danger: 'bg-white text-scarlet border border-scarlet/40 hover:bg-scarlet-light',
  }
  return (
    <button
      className={`inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium transition
        focus:outline-none focus-visible:ring-2 focus-visible:ring-scarlet/50 disabled:cursor-not-allowed ${styles[variant]} ${className}`}
      {...props}
    />
  )
}

export function StatusBadge({ status }) {
  const map = {
    open: ['OPEN', 'bg-emerald-600 text-white'],
    closed: ['CLOSED', 'bg-neutral-900 text-white'],
    unknown: ['CHECKING…', 'bg-neutral-200 text-neutral-700'],
    not_found: ['NOT FOUND', 'bg-amber-100 text-amber-900'],
  }
  const [label, cls] = map[status] || map.unknown
  return <span className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs font-bold tracking-wide ${cls}`}>{label}</span>
}

export function Toggle({ checked, onChange, label, disabled }) {
  return (
    <label className={`inline-flex items-center gap-2 select-none ${disabled ? 'opacity-50' : 'cursor-pointer'}`}>
      <span className={`relative inline-block h-5 w-9 rounded-full transition ${checked ? 'bg-scarlet' : 'bg-neutral-300'}`}>
        <input type="checkbox" className="sr-only" checked={checked} disabled={disabled}
               onChange={e => onChange(e.target.checked)} />
        <span className={`absolute top-0.5 left-0.5 h-4 w-4 rounded-full bg-white shadow transition ${checked ? 'translate-x-4' : ''}`} />
      </span>
      {label && <span className="text-sm">{label}</span>}
    </label>
  )
}

export function Field({ label, hint, children }) {
  return (
    <label className="block">
      <span className="block text-xs font-semibold uppercase tracking-wide text-neutral-600 mb-1">{label}</span>
      {children}
      {hint && <span className="block text-xs text-neutral-500 mt-1">{hint}</span>}
    </label>
  )
}

export const inputCls = 'w-full rounded-lg border border-neutral-300 bg-white px-3 py-2 text-sm focus:border-scarlet focus:outline-none focus:ring-2 focus:ring-scarlet/20'
