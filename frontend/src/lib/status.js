/**
 * Status vocabulary shared by all components: each status is colour + icon + label,
 * so meaning never depends on colour alone.
 */
import {
  CircleCheck, CircleX, TriangleAlert, CircleQuestionMark, RotateCw,
} from 'lucide-react'

export const DECISIONS = {
  ACCEPTED: {
    label: 'Accepted', icon: CircleCheck,
    badge: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20', accent: 'bg-emerald-500',
  },
  ACCEPTED_AFTER_CORRECTION: {
    label: 'Accepted after correction', icon: RotateCw,
    badge: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20', accent: 'bg-emerald-500',
  },
  REJECTED: {
    label: 'Rejected', icon: CircleX,
    badge: 'bg-red-50 text-red-700 ring-red-600/20', accent: 'bg-red-500',
  },
}

export const CHECK_STATUS = {
  pass: { label: 'Pass', icon: CircleCheck, text: 'text-emerald-600' },
  warn: { label: 'Warning', icon: TriangleAlert, text: 'text-amber-600' },
  fail: { label: 'Fail', icon: CircleX, text: 'text-red-600' },
  inconclusive: { label: 'Inconclusive', icon: CircleQuestionMark, text: 'text-slate-400' },
}

export const CHECK_LABELS = {
  blur: 'Sharpness', brightness: 'Brightness', glare: 'Glare', boundary: 'Page boundary',
  resolution: 'Resolution', readability: 'Readability', document: 'Document presence',
}

export const isAccepted = (decision) => decision === 'ACCEPTED' || decision === 'ACCEPTED_AFTER_CORRECTION'

/** "1,234,567" / "12.3" with sensible precision for any measured value. */
export function formatValue(v) {
  if (v === null || v === undefined) return '—'
  const n = Number(v)
  if (Math.abs(n) >= 1000) return Math.round(n).toLocaleString()
  if (Number.isInteger(n)) return String(n)
  // Small ratios (0.05 vs 0.15) need 2 significant figures or they both read "0.1".
  return Math.abs(n) < 1 ? String(Number(n.toPrecision(2))) : n.toFixed(1)
}
