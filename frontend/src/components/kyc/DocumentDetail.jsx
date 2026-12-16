import { useEffect, useRef, useState } from 'react'
import { X, Lock, ListChecks, Info, ScanSearch, ImageOff, Fingerprint } from 'lucide-react'
import { imageUrl } from '../../api'
import { Button, DecisionBadge } from '../ui'
import { ChecksTable } from '../ResultDetail'
import { DOC_STATUS, FIELD_STATUS, formatDate } from '../../lib/kyc'
import { StatusPill, ToneIcon } from './ui'

function Section({ icon: Icon, title, children }) {
  return (
    <section className="border-t border-slate-200 px-5 py-5 sm:px-6">
      <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold">
        {Icon && <Icon className="size-4 text-slate-400" aria-hidden />}{title}
      </h3>
      {children}
    </section>
  )
}

const BOX_TONE = { good: 'border-emerald-500', review: 'border-amber-500', bad: 'border-red-500', neutral: 'border-slate-400' }

/** Corrected image with one outline per field that has a location. */
function ImageWithBoxes({ doc, fields, active, onActive }) {
  const [reveal, setReveal] = useState(false)
  if (!doc.image_retained) {
    return (
      <div className="mx-5 mb-5 flex items-start gap-3 rounded-lg bg-slate-50 p-4 text-sm text-slate-600 ring-1 ring-slate-200 sm:mx-6">
        <ImageOff className="mt-0.5 size-4 shrink-0" aria-hidden />
        The image was deleted right after processing (it showed a full Aadhaar number, or image retention is off).
        Only the masked results below were kept.
      </div>
    )
  }
  const boxed = fields.filter((f) => f.box)
  return (
    <div className="px-5 pb-5 sm:px-6">
      <div className="relative mx-auto w-fit overflow-hidden rounded-lg bg-slate-100">
        <img src={imageUrl(reveal ? doc.corrected_url : doc.redacted_url)} alt={`${doc.kyc.document_name || 'Document'} photo${reveal ? '' : ', identifiers blacked out'}`}
             className="block max-h-[45vh] w-auto" />
        {boxed.map((f) => {
          const [x, y, w, h] = f.box
          const tone = FIELD_STATUS[f.status]?.tone || 'neutral'
          const on = active === f.name
          return (
            <button key={f.name} type="button" onMouseEnter={() => onActive(f.name)} onMouseLeave={() => onActive(null)}
                    onFocus={() => onActive(f.name)} onBlur={() => onActive(null)}
                    aria-label={`${f.label}: ${FIELD_STATUS[f.status]?.label}`}
                    className={`absolute rounded-sm border-2 transition-colors ${BOX_TONE[tone]} ${on ? 'bg-yellow-300/30' : 'bg-transparent'}`}
                    style={{ left: `${x * 100}%`, top: `${y * 100}%`, width: `${w * 100}%`, height: `${h * 100}%` }} />
          )
        })}
      </div>
      <div className="mt-2 flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-xs text-slate-500">
        <span>Outlines show where each field was read. Hover a field below to find it.</span>
        <label className="inline-flex cursor-pointer items-center gap-1.5">
          <input type="checkbox" checked={reveal} onChange={(e) => setReveal(e.target.checked)} className="accent-slate-900" />
          Reveal identifiers (reviewer)
        </label>
      </div>
      {reveal && (
        <p className="mt-2 rounded-lg bg-amber-50 p-2 text-center text-xs text-amber-900 ring-1 ring-amber-200">
          Showing the unredacted image to confirm flagged characters. In production this view needs a reviewer role and is audit-logged;
          this prototype has no sign-in.
        </p>
      )}
    </div>
  )
}

function shown(f) {
  if (f.normalised == null) return f.value ?? '—'
  return /^\d{4}-\d{2}-\d{2}$/.test(f.normalised) ? formatDate(f.normalised) : f.normalised
}

function FieldsTable({ fields, active, onActive }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-xs text-slate-500">
          <tr>
            <th className="pb-2 pr-3 font-medium">Field</th>
            <th className="pb-2 pr-3 font-medium">Value</th>
            <th className="pb-2 text-right font-medium">Confidence</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {fields.map((f) => {
            const meta = FIELD_STATUS[f.status]
            return (
              <tr key={f.name} tabIndex={f.box ? 0 : -1} onMouseEnter={() => onActive(f.name)} onMouseLeave={() => onActive(null)}
                  onFocus={() => onActive(f.name)} onBlur={() => onActive(null)}
                  className={`align-top outline-none ${active === f.name ? 'bg-yellow-50' : ''}`}>
                <td className="py-2.5 pr-3">
                  <span className="flex items-center gap-2 whitespace-nowrap">
                    <ToneIcon meta={meta} />
                    <span className="font-medium">{f.label}</span>
                    {f.sensitive && <Lock className="size-3 text-slate-400" aria-label="Sensitive: masked" />}
                  </span>
                  <span className="ml-6 text-xs text-slate-500">{meta?.label}{f.review_required ? ' · review' : ''}</span>
                </td>
                <td className="py-2.5 pr-3">
                  <p className={`break-words ${f.sensitive ? 'font-mono' : ''}`}>{shown(f)}</p>
                  {f.explanation && <p className="mt-0.5 text-xs text-slate-500">{f.explanation}</p>}
                  {f.validation && !f.validation.ok && <p className="mt-0.5 text-xs text-red-700">{f.validation.message}</p>}
                  {f.method && <p className="mt-0.5 text-xs text-slate-400">Method: {f.method}</p>}
                </td>
                <td className="py-2.5 text-right text-xs whitespace-nowrap text-slate-600 tabular-nums">
                  {f.confidence != null ? Math.round(f.confidence) : '—'}
                  {f.facts?.rereads && (
                    <p className="text-slate-400" title="Independent re-reads of the identifier at different scales">
                      re-reads {f.facts.rereads.agree}/{f.facts.rereads.total}
                    </p>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function Issues({ k }) {
  const c = k.completeness || {}
  const v = k.field_validation || {}
  const rows = [
    ...(c.missing || []).map((x) => ({ ...x, kind: 'Missing' })),
    ...(c.unreadable || []).map((x) => ({ ...x, kind: 'Unreadable' })),
    ...(v.failed || []).map((x) => ({ ...x, kind: 'Invalid' })),
    ...(v.review || []).map((x) => ({ ...x, kind: 'Check' })),
  ]
  if (!rows.length) return null
  return (
    <ul className="mt-3 space-y-1.5 text-sm">
      {rows.map((r, i) => (
        <li key={i} className="rounded-lg bg-slate-50 px-3 py-2 ring-1 ring-slate-200">
          <span className="font-medium">{r.kind}: {r.label}</span>
          <span className="block text-xs text-slate-600">{r.message}</span>
        </li>
      ))}
    </ul>
  )
}

export default function DocumentDetail({ doc, onClose }) {
  const closeRef = useRef(null)
  const [active, setActive] = useState(null)
  useEffect(() => {
    closeRef.current?.focus()
    const onKey = (e) => e.key === 'Escape' && onClose()
    document.addEventListener('keydown', onKey)
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { document.removeEventListener('keydown', onKey); document.body.style.overflow = overflow }
  }, [onClose])

  const k = doc.kyc
  const fields = Object.values(k.fields || {})
  const order = { unreadable: 0, invalid_format: 1, ambiguous: 2, low_confidence: 3, extracted: 4, missing: 5 }
  fields.sort((a, b) => order[a.status] - order[b.status])
  const ident = k.identification

  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-labelledby="doc-title">
      <div className="absolute inset-0 bg-slate-900/40" onClick={onClose} aria-hidden />
      <div className="relative flex h-full w-full max-w-2xl flex-col bg-white shadow-xl">
        <div className="flex items-start justify-between gap-3 px-5 py-4 sm:px-6">
          <div className="min-w-0">
            <h2 id="doc-title" className="truncate font-semibold">{k.document_name || 'Unrecognised document'}</h2>
            <p className="mt-0.5 truncate text-xs text-slate-500">
              {doc.filename}{k.version ? ` · ${k.version.label}` : ''}{doc.versions > 1 ? ` · upload #${doc.versions}` : ''}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <StatusPill meta={DOC_STATUS[k.status]} />
            <Button ref={closeRef} variant="ghost" className="p-1.5!" onClick={onClose} aria-label="Close document details">
              <X className="size-5" aria-hidden />
            </Button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto">
          <ImageWithBoxes doc={doc} fields={fields} active={active} onActive={setActive} />

          <Section icon={Info} title="Result">
            <p className="text-sm text-slate-700">{k.explanation}</p>
            {k.next_action && <p className="mt-2 text-sm font-medium text-slate-900">Next: {k.next_action}</p>}
            <Issues k={k} />
            <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
              <dt className="text-slate-500">A · Image quality</dt><dd><DecisionBadge decision={doc.inspection.decision} /></dd>
              <dt className="text-slate-500">B · Completeness</dt><dd>{k.completeness?.status?.replace('_', ' ').toLowerCase()}</dd>
              <dt className="text-slate-500">C · Field validation</dt><dd>{k.field_validation?.status?.replace('_', ' ').toLowerCase()}</dd>
            </dl>
          </Section>

          {fields.length > 0 && (
            <Section icon={ListChecks} title="Extracted fields">
              <FieldsTable fields={fields} active={active} onActive={setActive} />
              <p className="mt-3 flex items-start gap-1.5 text-xs text-slate-500">
                <Lock className="mt-0.5 size-3 shrink-0" aria-hidden />
                Identifiers are masked before they leave the server and are never stored unmasked. A valid format does not prove
                a document is genuine or belongs to the applicant.
              </p>
            </Section>
          )}

          {ident && (
            <Section icon={ScanSearch} title="Identification">
              <p className="text-sm text-slate-700">{ident.explanation}</p>
              {ident.evidence?.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {ident.evidence.map((e) => <span key={e} className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-700">{e}</span>)}
                </div>
              )}
              {k.checks?.mrz && (
                <p className="mt-3 flex items-start gap-1.5 text-sm text-slate-700">
                  <Fingerprint className="mt-0.5 size-4 shrink-0 text-slate-400" aria-hidden />
                  Machine-readable zone: {k.checks.mrz.message}
                </p>
              )}
            </Section>
          )}

          <Section title="Image quality checks">
            <p className="mb-3 text-sm text-slate-700">{doc.inspection.summary}</p>
            <ChecksTable checks={doc.inspection.checks} />
          </Section>
        </div>
      </div>
    </div>
  )
}
