import { useRef, useState } from 'react'
import {
  ListChecks, Scale, ShieldCheck, Trash2, RefreshCcw, Replace, Eye, Info, StickyNote, UserSearch, TriangleAlert, X, Lock,
} from 'lucide-react'
import { imageUrl } from '../../api'
import { Button, Card, DecisionBadge, Spinner } from '../ui'
import UploadZone from '../UploadZone'
import {
  APP_STATUS, CONSISTENCY, DOC_STATUS, DUPLICATE, FIELD_NAMES, FIELD_STATUS, REQ_STATUS, formatDate, formatTime,
} from '../../lib/kyc'
import { StatusPill, ToneIcon } from './ui'

function Panel({ icon: Icon, title, children, aside, id }) {
  return (
    <Card className="p-5" aria-labelledby={id}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h3 id={id} className="flex items-center gap-2 text-sm font-semibold">
          {Icon && <Icon className="size-4 text-slate-400" aria-hidden />}{title}
        </h3>
        {aside}
      </div>
      {children}
    </Card>
  )
}

/** Two-step button instead of window.confirm (keeps keyboard focus, never blocks the page). */
function ConfirmButton({ label, confirmLabel, onConfirm, disabled, icon: Icon = Trash2 }) {
  const [armed, setArmed] = useState(false)
  if (!armed) {
    return (
      <Button variant="ghost" className="px-2! py-1! text-xs" disabled={disabled} onClick={() => setArmed(true)}>
        <Icon className="size-3.5" aria-hidden />{label}
      </Button>
    )
  }
  return (
    <span className="inline-flex items-center gap-1">
      <Button variant="secondary" className="px-2! py-1! text-xs text-red-700!" onClick={() => { setArmed(false); onConfirm() }}>{confirmLabel}</Button>
      <Button variant="ghost" className="px-2! py-1! text-xs" onClick={() => setArmed(false)}>Cancel</Button>
    </span>
  )
}

function Header({ report, onDelete }) {
  const meta = APP_STATUS[report.status]
  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs text-slate-500">{report.workflow.name}</p>
          <h2 className="mt-0.5 font-mono text-lg font-semibold">{report.id}</h2>
          <p className="text-xs text-slate-500">
            {report.reference ? `${report.reference} · ` : ''}Created {formatTime(report.created_at)}
          </p>
        </div>
        <div className="flex flex-col items-end gap-2">
          <StatusPill meta={meta} size="lg" />
          <ConfirmButton label="Delete application" confirmLabel="Delete it and its images" onConfirm={onDelete} />
        </div>
      </div>
      <p className="mt-3 text-sm text-slate-700">{report.explanation}</p>
    </Card>
  )
}

function ActionList({ report }) {
  const actions = report.next_actions
  const review = report.decisions.human_review.items
  const notes = report.notes || []
  if (!actions.length && !review.length && !notes.length) return null
  return (
    <Panel icon={TriangleAlert} title="What needs to happen next" id="next-actions">
      <ul className="space-y-2 text-sm">
        {actions.map((a, i) => (
          <li key={`a${i}`} className="flex gap-2.5 rounded-lg bg-red-50 px-3 py-2 text-red-900 ring-1 ring-red-200">
            <TriangleAlert className="mt-0.5 size-4 shrink-0 text-red-600" aria-hidden />
            <span><span className="sr-only">Action: </span>{a.text}</span>
          </li>
        ))}
        {review.map((r, i) => (
          <li key={`r${i}`} className="flex gap-2.5 rounded-lg bg-amber-50 px-3 py-2 text-amber-950 ring-1 ring-amber-200">
            <UserSearch className="mt-0.5 size-4 shrink-0 text-amber-600" aria-hidden />
            <span><span className="font-medium">Human review: </span>{r.text}</span>
          </li>
        ))}
        {notes.map((n, i) => (
          <li key={`n${i}`} className="flex gap-2.5 rounded-lg bg-slate-50 px-3 py-2 text-slate-700 ring-1 ring-slate-200">
            <StickyNote className="mt-0.5 size-4 shrink-0 text-slate-400" aria-hidden />
            <span><span className="font-medium">Note: </span>{n.text}</span>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

function Requirements({ report }) {
  return (
    <Panel icon={ListChecks} title="Requirements" id="requirements">
      <ul className="divide-y divide-slate-100">
        {report.requirements.map((r) => {
          const meta = REQ_STATUS[r.status]
          return (
            <li key={r.id} className="py-3 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="flex items-center gap-2 font-medium"><ToneIcon meta={meta} />{r.label}</p>
                <StatusPill meta={meta} />
              </div>
              <p className="mt-1 ml-6 text-sm text-slate-600">{r.explanation}</p>
              <div className="mt-2 ml-6 flex flex-wrap gap-1.5" aria-label="Accepted documents">
                {r.alternatives.map((a) => {
                  const used = r.satisfied_by === a.type
                  return (
                    <span key={a.type} title={a.supported ? 'Checked automatically' : 'Accepted by policy, but not supported for automatic checks: manual review'}
                          className={`rounded-md px-2 py-0.5 text-xs ring-1 ring-inset ${used ? 'bg-emerald-50 font-medium text-emerald-800 ring-emerald-600/20'
                            : a.supported ? 'bg-white text-slate-700 ring-slate-300' : 'bg-slate-50 text-slate-400 ring-slate-200'}`}>
                      {a.name}{!a.supported && ' · manual'}
                    </span>
                  )
                })}
              </div>
              {r.source && <p className="mt-1.5 ml-6 text-xs text-slate-400">Source: {r.source}</p>}
            </li>
          )
        })}
      </ul>
    </Panel>
  )
}

function fieldProblems(k) {
  return Object.values(k.fields || {}).filter((f) => ['unreadable', 'invalid_format', 'ambiguous', 'low_confidence'].includes(f.status)
    || (f.status === 'missing' && (k.completeness?.missing || []).some((m) => m.field === f.name)))
}

function DocumentCard({ doc, busy, onOpen, onReplace, onReprocess, onRemove }) {
  const k = doc.kyc
  const fileRef = useRef(null)
  const problems = fieldProblems(k)
  const duplicate = doc.duplicate_of
  return (
    <li className="flex gap-4 p-4">
      <button type="button" onClick={onOpen} className="hidden size-20 shrink-0 overflow-hidden rounded-lg bg-slate-100 ring-1 ring-slate-200 sm:block"
              aria-label={`Open ${k.document_name || doc.filename}`}>
        {doc.image_retained
          ? <img src={imageUrl(doc.redacted_url)} alt="" className="size-full object-cover" onError={(e) => { e.currentTarget.style.display = 'none' }} />
          : <Lock className="m-auto size-5 text-slate-400" aria-hidden />}
      </button>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="font-medium">{k.document_name || 'Unrecognised document'}</p>
            <p className="truncate text-xs text-slate-500">{doc.filename}{k.version ? ` · ${k.version.label}` : ''}{doc.versions > 1 ? ` · upload #${doc.versions}` : ''}</p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {duplicate && <StatusPill meta={DUPLICATE} />}
            <StatusPill meta={DOC_STATUS[k.status]} />
          </div>
        </div>
        <p className="mt-1.5 text-sm text-slate-600">{duplicate ? doc.duplicate_reason : k.explanation}</p>
        <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-slate-500">Photo:</span><DecisionBadge decision={doc.inspection.decision} />
          {problems.map((f) => (
            <span key={f.name} className="inline-flex items-center gap-1 rounded-md bg-slate-50 px-1.5 py-0.5 ring-1 ring-slate-200">
              <ToneIcon meta={FIELD_STATUS[f.status]} className="size-3" />{f.label}: {FIELD_STATUS[f.status].label.toLowerCase()}
            </span>
          ))}
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-1">
          <Button variant="ghost" className="px-2! py-1! text-xs" onClick={onOpen}><Eye className="size-3.5" aria-hidden />Details</Button>
          <Button variant="ghost" className="px-2! py-1! text-xs" disabled={busy} onClick={() => fileRef.current?.click()}>
            <Replace className="size-3.5" aria-hidden />Replace
          </Button>
          <Button variant="ghost" className="px-2! py-1! text-xs" disabled={busy || !doc.image_retained} onClick={onReprocess}
                  title={doc.image_retained ? 'Run the checks again on the stored image' : 'Image not stored: upload it again instead'}>
            {busy ? <Spinner className="size-3.5" /> : <RefreshCcw className="size-3.5" aria-hidden />}Reprocess
          </Button>
          <ConfirmButton label="Remove" confirmLabel="Remove document" onConfirm={onRemove} disabled={busy} />
          <input ref={fileRef} type="file" accept=".jpg,.jpeg,.png,image/jpeg,image/png" className="hidden" aria-label={`Replacement for ${doc.filename}`}
                 onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) onReplace(f) }} />
        </div>
      </div>
    </li>
  )
}

function PendingRow({ item, onDismiss }) {
  const label = { queued: 'Waiting…', uploading: `Uploading ${item.progress}%`, analysing: 'Checking quality and reading fields…' }[item.status]
  return (
    <li className="flex items-center gap-3 p-4 text-sm">
      {item.status === 'error' ? <TriangleAlert className="size-4 text-red-600" aria-hidden /> : <Spinner />}
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{item.fileName}{item.replaceId ? ' (replacement)' : ''}</p>
        <p className={`text-xs ${item.status === 'error' ? 'text-red-700' : 'text-slate-500'}`}>{item.status === 'error' ? item.error : label}</p>
      </div>
      {item.status === 'error' && (
        <Button variant="ghost" className="p-1!" onClick={onDismiss} aria-label="Dismiss"><X className="size-4" aria-hidden /></Button>
      )}
    </li>
  )
}

function Consistency({ report }) {
  const rows = report.consistency
  const conflicts = report.identity_conflicts || []
  return (
    <Panel icon={Scale} title="Cross-document consistency" id="consistency">
      {conflicts.map((c, i) => (
        <p key={i} className="mb-3 flex gap-2 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-950 ring-1 ring-amber-200">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-amber-600" aria-hidden />{c.explanation}
        </p>
      ))}
      {rows.length === 0 ? (
        <p className="text-sm text-slate-500">Shown once two readable documents share a field (name, date of birth, father's name, address).</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-slate-500">
              <tr><th className="pb-2 pr-3 font-medium">Field</th><th className="pb-2 pr-3 font-medium">Values</th><th className="pb-2 font-medium">Result</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((c, i) => (
                <tr key={i} className={`align-top ${c.severity === 'review' ? 'bg-amber-50/60' : ''}`}>
                  <td className="py-2.5 pr-3 font-medium whitespace-nowrap">{FIELD_NAMES[c.field] || c.field}</td>
                  <td className="py-2.5 pr-3">
                    {c.documents.map((d) => (
                      <p key={d.id}><span className="text-slate-500">{d.name}:</span> {c.field === 'dob' ? formatDate(d.value) : d.value}</p>
                    ))}
                  </td>
                  <td className="py-2.5">
                    <span className="flex items-center gap-1.5 whitespace-nowrap"><ToneIcon meta={CONSISTENCY[c.result]} />{CONSISTENCY[c.result]?.label}</span>
                    <span className="text-xs text-slate-500">{c.explanation}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-3 text-xs text-slate-500">
        Differences are never resolved automatically. Minor variations (initials, a missing middle name, transliteration) are shown but do not block.
      </p>
    </Panel>
  )
}

function Decisions({ report }) {
  const d = report.decisions
  const row = (label, value) => (
    <div className="flex justify-between gap-4 py-1.5"><dt className="text-slate-500">{label}</dt><dd className="text-right tabular-nums">{value}</dd></div>
  )
  return (
    <Panel icon={ShieldCheck} title="Decisions" id="decisions">
      <dl className="divide-y divide-slate-100 text-sm">
        {row('A · Image quality', `${d.image_quality.passed} passed · ${d.image_quality.failed} rejected`)}
        {row('B · Document completeness', `${d.document_completeness.complete} complete · ${d.document_completeness.incomplete} incomplete`)}
        {row('C · Field validation', `${d.field_validation.passed} passed · ${d.field_validation.review} review · ${d.field_validation.failed} failed`)}
        {row('D · Application', APP_STATUS[d.application]?.label)}
        {row('E · External verification', d.verification.status.replace('_', ' ').toLowerCase())}
      </dl>
      <p className="mt-3 flex items-start gap-2 rounded-lg bg-slate-50 p-3 text-xs text-slate-600 ring-1 ring-slate-200">
        <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
        <span>{d.verification.explanation} {report.disclaimer}</span>
      </p>
    </Panel>
  )
}

export default function ApplicationReport({ report, maxMb, pending, busyDoc, onUpload, onReplace, onReprocess, onRemove, onDismiss, onOpen, onDeleteApplication }) {
  return (
    <div className="space-y-4">
      <Header report={report} onDelete={onDeleteApplication} />
      <ActionList report={report} />
      <Requirements report={report} />

      <UploadZone onFiles={onUpload} maxMb={maxMb} title="Add documents to this application"
                  hint="Each photo is checked for quality, then identified and read." />

      <Panel icon={ListChecks} title={`Documents (${report.documents.length})`} id="documents">
        {report.documents.length === 0 && pending.length === 0 ? (
          <p className="text-sm text-slate-500">No documents yet.</p>
        ) : (
          <ul className="-mx-5 -mb-5 divide-y divide-slate-100 border-t border-slate-100">
            {report.documents.map((doc) => (
              <DocumentCard key={doc.id} doc={doc} busy={busyDoc === doc.id || pending.some((p) => p.replaceId === doc.id && p.status !== 'error')}
                            onOpen={() => onOpen(doc.id)} onReplace={(f) => onReplace(doc.id, f)}
                            onReprocess={() => onReprocess(doc.id)} onRemove={() => onRemove(doc.id)} />
            ))}
            {pending.map((p) => <PendingRow key={p.id} item={p} onDismiss={() => onDismiss(p.id)} />)}
          </ul>
        )}
      </Panel>

      <Consistency report={report} />
      <Decisions report={report} />
    </div>
  )
}
