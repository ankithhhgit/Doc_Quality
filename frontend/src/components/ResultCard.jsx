import { useState } from 'react'
import { ArrowRight, RefreshCw, RotateCw, Tag, Trash2, CircleAlert, TriangleAlert } from 'lucide-react'
import { imageUrl } from '../api'
import { Button, Card, DecisionBadge, Spinner, StatusIcon } from './ui'
import { DECISIONS, CHECK_LABELS, formatValue } from '../lib/status'

const STAGE_TEXT = {
  queued: 'Waiting…',
  uploading: 'Uploading',
  analysing: 'Analysing image…',
}

function Thumb({ src, alt }) {
  const [broken, setBroken] = useState(false)   // e.g. a corrupt file the browser can't decode either
  return (
    <div className="h-44 w-full overflow-hidden rounded-lg bg-slate-100 sm:h-28 sm:w-28 sm:shrink-0">
      {src && !broken && <img src={src} alt={alt} className="size-full object-cover" loading="lazy" onError={() => setBroken(true)} />}
    </div>
  )
}

export function Reason({ r }) {
  const measured = r.measured !== null && r.measured !== undefined
  return (
    <li className="rounded-lg bg-red-50/60 p-3 ring-1 ring-inset ring-red-100">
      <p className="text-sm font-medium text-red-800">{r.message}</p>
      {r.fix && (
        <p className="mt-1 flex gap-1.5 text-sm text-slate-700">
          <ArrowRight className="mt-0.5 size-3.5 shrink-0 text-slate-400" aria-hidden />
          <span>{r.fix}</span>
        </p>
      )}
      {measured && (
        <p className="mt-1.5 text-xs text-slate-500 tabular-nums">
          {CHECK_LABELS[r.check] ?? r.check}: measured {formatValue(r.measured)}
          {r.threshold !== null && r.threshold !== undefined && <> · threshold {formatValue(r.threshold)}</>}
          {r.unit && <> · {r.unit}</>}
        </p>
      )}
    </li>
  )
}

/** One row of compact check icons: a glanceable overview of all seven checks. */
export function CheckStrip({ checks }) {
  return (
    <ul className="flex flex-wrap gap-x-3 gap-y-1" aria-label="Quality checks">
      {Object.entries(checks).map(([name, c]) => (
        <li key={name} className="inline-flex items-center gap-1 text-xs text-slate-600" title={c.message}>
          <StatusIcon status={c.status} className="size-3.5" />
          {CHECK_LABELS[name] ?? name}
        </li>
      ))}
    </ul>
  )
}

export default function ResultCard({ item, onOpen, onRetry, onRemove }) {
  const { status, result: r, error, fileName, previewUrl, progress } = item
  const busy = status in STAGE_TEXT
  const thumb = r ? imageUrl(r.corrected_url) : previewUrl

  return (
    <Card className="relative overflow-hidden">
      {r && <span className={`absolute inset-y-0 left-0 w-1 ${DECISIONS[r.decision]?.accent}`} aria-hidden />}
      <div className="flex flex-col gap-4 p-4 sm:flex-row">
        <Thumb src={thumb} alt={fileName} />

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <p className="min-w-0 truncate text-sm font-medium" title={fileName}>{fileName}</p>
            {r && <DecisionBadge decision={r.decision} />}
          </div>

          {busy && (
            <div className="mt-3" aria-live="polite">
              <p className="flex items-center gap-2 text-sm text-slate-600">
                <Spinner /> {STAGE_TEXT[status]}{status === 'uploading' && progress != null ? ` ${progress}%` : ''}
              </p>
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-100">
                <div className={`h-full rounded-full bg-slate-900 transition-all ${status === 'analysing' ? 'w-full animate-pulse' : ''}`}
                     style={status === 'uploading' ? { width: `${progress ?? 0}%` } : status === 'queued' ? { width: 0 } : undefined} />
              </div>
            </div>
          )}

          {status === 'error' && (
            <div className="mt-3 flex items-start gap-2 rounded-lg bg-amber-50 p-3 text-sm text-amber-900 ring-1 ring-inset ring-amber-200">
              <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
              <div>
                <p className="font-medium">Could not inspect this file</p>
                <p className="mt-0.5">{error}</p>
              </div>
            </div>
          )}

          {r && (
            <>
              {r.decision === 'REJECTED' ? (
                <ul className="mt-3 space-y-2">
                  {r.reasons.map((reason) => <Reason key={reason.code} r={reason} />)}
                </ul>
              ) : (
                <p className="mt-2 text-sm text-slate-600">{r.summary}</p>
              )}

              <div className="mt-3 flex flex-wrap gap-2">
                {r.orientation?.corrected && (
                  <span className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
                    <RotateCw className="size-3" aria-hidden /> Orientation corrected
                  </span>
                )}
                {r.classification && (
                  <span className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
                    <Tag className="size-3" aria-hidden /> {r.classification.document_type}
                  </span>
                )}
                {r.warnings?.some((w) => w.status === 'warn') && (
                  <span className="inline-flex items-center gap-1 rounded-md bg-amber-50 px-2 py-0.5 text-xs text-amber-800">
                    <TriangleAlert className="size-3" aria-hidden />
                    {r.warnings.filter((w) => w.status === 'warn').length} warning(s)
                  </span>
                )}
              </div>

              <div className="mt-3 border-t border-slate-100 pt-3">
                <CheckStrip checks={r.checks} />
              </div>
            </>
          )}
        </div>
      </div>

      {(r || status === 'error') && (
        <div className="flex justify-end gap-1 border-t border-slate-100 bg-slate-50/60 px-3 py-2">
          <Button variant="ghost" className="px-2.5! py-1.5!" onClick={onRemove} aria-label={`Remove ${fileName}`}>
            <Trash2 className="size-4" aria-hidden />
          </Button>
          {status === 'error' && item.retryable && (
            <Button variant="ghost" className="py-1.5!" onClick={onRetry}>
              <RefreshCw className="size-4" aria-hidden /> Retry
            </Button>
          )}
          {r && (
            <Button variant="ghost" className="py-1.5!" onClick={onOpen}>
              Details <ArrowRight className="size-4" aria-hidden />
            </Button>
          )}
        </div>
      )}
    </Card>
  )
}
