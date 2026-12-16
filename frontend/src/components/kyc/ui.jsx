import { badgeClass, TONE_TEXT } from '../../lib/kyc'

/** Status pill: colour + icon + text (meta from lib/kyc.js). */
export function StatusPill({ meta, size = 'md', className = '' }) {
  if (!meta) return null
  const Icon = meta.icon
  const pad = size === 'lg' ? 'px-3 py-1.5 text-sm' : 'px-2 py-0.5 text-xs'
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-medium ring-1 ring-inset ${pad} ${badgeClass(meta.tone)} ${className}`}>
      <Icon className={size === 'lg' ? 'size-4' : 'size-3.5'} aria-hidden />
      {meta.label}
    </span>
  )
}

/** Icon only, with the label for screen readers and as a tooltip. */
export function ToneIcon({ meta, className = 'size-4' }) {
  if (!meta) return null
  const Icon = meta.icon
  return <Icon className={`${className} shrink-0 ${TONE_TEXT[meta.tone]}`} role="img" aria-label={meta.label} title={meta.label} />
}
