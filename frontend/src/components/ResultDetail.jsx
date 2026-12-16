import { useEffect, useRef, useState } from 'react'
import { X, Copy, Check, ScanText, Tag, RotateCw, Clock, Info } from 'lucide-react'
import { imageUrl } from '../api'
import { Reason } from './ResultCard'
import { Button, DecisionBadge, StatusIcon } from './ui'
import { CHECK_LABELS, CHECK_STATUS, formatValue, isAccepted } from '../lib/status'

function Section({ icon: Icon, title, children, aside }) {
  return (
    <section className="border-t border-slate-200 px-5 py-5 sm:px-6">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          {Icon && <Icon className="size-4 text-slate-400" aria-hidden />}{title}
        </h3>
        {aside}
      </div>
      {children}
    </section>
  )
}

function ImageViewer({ r }) {
  const [view, setView] = useState('corrected')
  const src = imageUrl(view === 'corrected' ? r.corrected_url : r.original_url)
  return (
    <div className="px-5 pb-5 sm:px-6">
      <div className="grid place-items-center overflow-hidden rounded-lg bg-slate-100">
        <img src={src} alt={`${view} image`} className="max-h-[50vh] w-auto object-contain" />
      </div>
      <div className="mt-2 inline-flex rounded-lg bg-slate-100 p-0.5 text-xs" role="group" aria-label="Image version">
        {['corrected', 'original'].map((v) => (
          <button key={v} type="button" onClick={() => setView(v)} aria-pressed={view === v}
                  className={`rounded-md px-2.5 py-1 capitalize ${view === v ? 'bg-white font-medium shadow-sm' : 'text-slate-600'}`}>
            {v}
          </button>
        ))}
      </div>
      {r.orientation?.corrected && (
        <span className="ml-2 text-xs text-slate-500">The original upload is preserved unchanged.</span>
      )}
    </div>
  )
}

export function ChecksTable({ checks }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-xs text-slate-500">
          <tr>
            <th className="pb-2 pr-3 font-medium">Check</th>
            <th className="pb-2 pr-3 font-medium">Finding</th>
            <th className="pb-2 text-right font-medium">Measured</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {Object.entries(checks).map(([name, c]) => (
            <tr key={name} className="align-top">
              <td className="py-2.5 pr-3">
                <span className="flex items-center gap-2 whitespace-nowrap">
                  <StatusIcon status={c.status} />
                  <span className="font-medium">{CHECK_LABELS[name] ?? name}</span>
                </span>
                <span className="ml-6 text-xs text-slate-500">{CHECK_STATUS[c.status]?.label}</span>
              </td>
              <td className="py-2.5 pr-3 text-slate-700">
                {c.message}
                {c.status !== 'pass' && c.fix && <p className="mt-0.5 text-xs text-slate-500">{c.fix}</p>}
              </td>
              <td className="py-2.5 text-right text-xs whitespace-nowrap text-slate-600 tabular-nums">
                {formatValue(c.score)}
                {c.threshold !== null && <p className="text-slate-400">limit {formatValue(c.threshold)}</p>}
                {c.unit && <p className="max-w-32 truncate text-slate-400" title={c.unit}>{c.unit}</p>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function CopyButton({ text }) {
  const [done, setDone] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      setDone(true)
      setTimeout(() => setDone(false), 1500)
    } catch { /* clipboard blocked (e.g. non-HTTPS on a phone): ignore */ }
  }
  return (
    <Button variant="ghost" className="px-2! py-1! text-xs" onClick={copy}>
      {done ? <Check className="size-3.5" aria-hidden /> : <Copy className="size-3.5" aria-hidden />}
      {done ? 'Copied' : 'Copy'}
    </Button>
  )
}

function OcrSection({ r }) {
  const ocr = r.ocr
  if (!ocr.available) {
    return (
      <Section icon={ScanText} title="Extracted text">
        <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{ocr.error || 'OCR is unavailable on this server.'}</p>
      </Section>
    )
  }
  if (!isAccepted(r.decision)) {
    return (
      <Section icon={ScanText} title="Extracted text">
        <p className="text-sm text-slate-500">
          Text is only extracted for accepted images; text read from a poor-quality photo is unreliable.
          OCR still read {ocr.confident_words} word(s) confidently as evidence for the quality checks.
        </p>
      </Section>
    )
  }
  return (
    <Section icon={ScanText} title="Extracted text" aside={ocr.text && <CopyButton text={ocr.text} />}>
      <p className="mb-2 text-xs text-slate-500 tabular-nums">
        {ocr.word_count} words · {ocr.confident_words} read with high confidence · mean confidence {formatValue(ocr.mean_confidence)}%
      </p>
      {ocr.text
        ? <pre className="max-h-72 overflow-auto rounded-lg bg-slate-50 p-3 font-mono text-xs leading-relaxed whitespace-pre-wrap text-slate-800 ring-1 ring-slate-200">{ocr.text}</pre>
        : <p className="text-sm text-slate-500">No text found. The document was still accepted because every quality check passed.</p>}
    </Section>
  )
}

function ClassificationSection({ c }) {
  if (!c) return null
  const scores = Object.entries(c.scores).sort((a, b) => b[1] - a[1])
  return (
    <Section icon={Tag} title="Document type">
      <div className="flex flex-wrap items-baseline gap-2">
        <p className="text-lg font-semibold">{c.document_type}</p>
        <span className="text-xs text-slate-500">confidence: {c.confidence}</span>
      </div>
      <p className="mt-1 text-sm text-slate-600">{c.explanation}</p>
      {c.matched_keywords.length > 0 && c.document_type !== 'Unknown' && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {c.matched_keywords.map((k) => (
            <span key={k} className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-700">{k}</span>
          ))}
        </div>
      )}
      <details className="mt-3 text-xs text-slate-500">
        <summary className="cursor-pointer select-none">Rule scores for every type</summary>
        <ul className="mt-2 grid grid-cols-2 gap-x-6 gap-y-1 sm:grid-cols-3">
          {scores.map(([t, s]) => <li key={t} className="flex justify-between tabular-nums"><span>{t}</span><span>{s}</span></li>)}
        </ul>
      </details>
    </Section>
  )
}

function OrientationSection({ o }) {
  const exif = o.exif_orientation ? `${o.exif_orientation} (${o.exif_meaning})` : 'none'
  const osd = o.osd_rotate === null ? 'not available (too little text)' :
    `${o.osd_rotate}° · confidence ${o.osd_confidence}${o.osd_input === 'binarised' ? ' · binarised retry' : ''}`
  return (
    <Section icon={RotateCw} title="Orientation">
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
        <dt className="text-slate-500">EXIF tag</dt><dd>{exif}{o.exif_applied && ' → applied'}</dd>
        <dt className="text-slate-500">Text orientation (OSD)</dt><dd>{osd}</dd>
        <dt className="text-slate-500">Outcome</dt>
        <dd>{o.corrected ? 'Rotated to upright' : 'Already upright'} <span className="text-slate-400">({o.osd_method?.replaceAll('_', ' ')})</span></dd>
      </dl>
    </Section>
  )
}

export default function ResultDetail({ result: r, onClose }) {
  const closeRef = useRef(null)
  useEffect(() => {
    closeRef.current?.focus()
    const onKey = (e) => e.key === 'Escape' && onClose()
    document.addEventListener('keydown', onKey)
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { document.removeEventListener('keydown', onKey); document.body.style.overflow = overflow }
  }, [onClose])

  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-labelledby="detail-title">
      <div className="absolute inset-0 bg-slate-900/40" onClick={onClose} aria-hidden />
      <div className="relative flex h-full w-full max-w-2xl flex-col bg-white shadow-xl">
        <div className="flex items-start justify-between gap-3 px-5 py-4 sm:px-6">
          <div className="min-w-0">
            <h2 id="detail-title" className="truncate font-semibold">{r.filename}</h2>
            <p className="mt-0.5 flex flex-wrap items-center gap-x-3 text-xs text-slate-500 tabular-nums">
              <span>{r.corrected_width}×{r.corrected_height} px</span>
              <span className="inline-flex items-center gap-1"><Clock className="size-3" aria-hidden />{(r.processing_ms / 1000).toFixed(1)} s</span>
            </p>
          </div>
          <div className="flex items-center gap-2">
            <DecisionBadge decision={r.decision} />
            <Button ref={closeRef} variant="ghost" className="p-1.5!" onClick={onClose} aria-label="Close details">
              <X className="size-5" aria-hidden />
            </Button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto">
          <ImageViewer r={r} />
          <Section icon={Info} title={r.decision === 'REJECTED' ? 'Why it was rejected' : 'Result'}>
            {r.decision === 'REJECTED'
              ? <ul className="space-y-2">{r.reasons.map((x) => <Reason key={x.code} r={x} />)}</ul>
              : <p className="text-sm text-slate-700">{r.summary}</p>}
          </Section>
          <ClassificationSection c={r.classification} />
          <OcrSection r={r} />
          <Section title="Quality checks"><ChecksTable checks={r.checks} /></Section>
          <OrientationSection o={r.orientation} />
        </div>
      </div>
    </div>
  )
}
