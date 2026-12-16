/**
 * Shared UI vocabulary. Every status is colour + icon + text label together,
 * so meaning never depends on colour alone (colour-blind users, greyscale print).
 */
import { LoaderCircle } from 'lucide-react'
import { DECISIONS, CHECK_STATUS } from '../lib/status'

export function DecisionBadge({ decision, size = 'md' }) {
  const d = DECISIONS[decision]
  if (!d) return null
  const Icon = d.icon
  const pad = size === 'lg' ? 'px-3 py-1.5 text-sm' : 'px-2 py-0.5 text-xs'
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full font-medium ring-1 ring-inset ${pad} ${d.badge}`}>
      <Icon className={size === 'lg' ? 'size-4' : 'size-3.5'} aria-hidden />
      {d.label}
    </span>
  )
}

export function StatusIcon({ status, className = 'size-4' }) {
  const s = CHECK_STATUS[status] || CHECK_STATUS.inconclusive
  const Icon = s.icon
  return <Icon className={`${className} shrink-0 ${s.text}`} aria-label={s.label} role="img" />
}

export function Spinner({ className = 'size-4' }) {
  return <LoaderCircle className={`${className} animate-spin text-slate-500`} aria-hidden />
}

export function Card({ className = '', children, ...rest }) {
  return (
    <div className={`rounded-xl border border-slate-200 bg-white shadow-sm ${className}`} {...rest}>
      {children}
    </div>
  )
}

export function Button({ variant = 'secondary', className = '', children, ...rest }) {
  const styles = {
    primary: 'bg-slate-900 text-white hover:bg-slate-800 disabled:bg-slate-400',
    secondary: 'bg-white text-slate-700 ring-1 ring-inset ring-slate-300 hover:bg-slate-50 disabled:text-slate-400',
    ghost: 'text-slate-600 hover:bg-slate-100 hover:text-slate-900',
  }
  return (
    <button
      type="button"
      className={`inline-flex items-center justify-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors
        focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900 disabled:cursor-not-allowed
        ${styles[variant]} ${className}`}
      {...rest}
    >
      {children}
    </button>
  )
}
