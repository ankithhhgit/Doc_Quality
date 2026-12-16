import { useCallback, useEffect, useState } from 'react'
import { FlaskConical, RefreshCw, CircleCheck, CircleX, Target, Info } from 'lucide-react'
import { getEvaluation, errorMessage, imageUrl } from '../api'
import { Button, Card, DecisionBadge, Spinner } from './ui'
import KycEvaluation from './kyc/KycEvaluation'

const CATEGORY_LABELS = {
  clear: 'Clear', blurry: 'Blurry', dark: 'Dark', glare: 'Glare', cropped: 'Cropped',
  low_resolution: 'Low resolution', non_document: 'Non-document', rotated: 'Rotated', edge_case: 'Edge cases',
}

function Tile({ label, value, sub }) {
  return (
    <Card className="p-4">
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-slate-500">{sub}</p>}
    </Card>
  )
}

/**
 * 2x2 confusion matrix. Shading is one sequential hue (darker = more images);
 * every cell also prints its meaning and count, so colour is never needed to read it.
 */
function ConfusionMatrix({ e }) {
  const m = e.confusion_matrix.matrix
  const max = Math.max(1, ...Object.values(m).flatMap((row) => Object.values(row)))
  const cell = (expected, predicted, meaning) => {
    const n = m[expected][predicted]
    const t = n / max
    const correct = expected === predicted
    const bg = n === 0 ? 'rgb(248 250 252)' : `rgba(30, 64, 175, ${0.12 + 0.78 * t})`
    const dark = n > 0 && t > 0.45
    return (
      <div className="grid min-h-24 place-items-center rounded-lg p-3 text-center ring-1 ring-inset ring-slate-200"
           style={{ background: bg }} title={`Expected ${expected.toLowerCase()}, predicted ${predicted.toLowerCase()}: ${n}`}>
        <div className={dark ? 'text-white' : 'text-slate-800'}>
          <p className="text-2xl font-semibold tabular-nums">{n}</p>
          <p className={`mt-0.5 flex items-center justify-center gap-1 text-xs ${dark ? 'text-blue-50' : 'text-slate-600'}`}>
            {correct ? <CircleCheck className="size-3" aria-hidden /> : <CircleX className="size-3" aria-hidden />}
            {meaning}
          </p>
        </div>
      </div>
    )
  }
  return (
    <Card className="p-5">
      <h3 className="text-sm font-semibold">Confusion matrix</h3>
      <p className="mt-0.5 text-xs text-slate-500">Rows: expected decision · Columns: the system's decision</p>
      <div className="mt-4 grid grid-cols-[auto_1fr_1fr] gap-2 text-xs">
        <div />
        <p className="text-center font-medium text-slate-600">Predicted accept</p>
        <p className="text-center font-medium text-slate-600">Predicted reject</p>
        <p className="self-center pr-1 text-right font-medium text-slate-600">Expected<br />accept</p>
        {cell('ACCEPT', 'ACCEPT', 'Correct accept')}
        {cell('ACCEPT', 'REJECT', 'False reject')}
        <p className="self-center pr-1 text-right font-medium text-slate-600">Expected<br />reject</p>
        {cell('REJECT', 'ACCEPT', 'False accept')}
        {cell('REJECT', 'REJECT', 'Correct reject')}
      </div>
    </Card>
  )
}

function CategoryBars({ perCategory }) {
  return (
    <Card className="p-5">
      <h3 className="text-sm font-semibold">Results by category</h3>
      <p className="mt-0.5 text-xs text-slate-500">Correct decisions out of the images in each category</p>
      <ul className="mt-4 space-y-3">
        {Object.entries(perCategory).map(([cat, c]) => {
          const pct = (100 * c.decision_correct) / c.total
          return (
            <li key={cat} title={`${c.decision_correct} of ${c.total} correct; right reason for ${c.reason_correct}`}>
              <div className="flex justify-between text-sm">
                <span>{CATEGORY_LABELS[cat] ?? cat}</span>
                <span className="tabular-nums text-slate-600">{c.decision_correct}/{c.total}</span>
              </div>
              <div className="mt-1 h-2 overflow-hidden rounded-full bg-slate-100">
                <div className="h-full rounded-full bg-blue-700" style={{ width: `${pct}%` }} />
              </div>
            </li>
          )
        })}
      </ul>
    </Card>
  )
}

function ResultsTable({ rows }) {
  return (
    <Card className="overflow-hidden">
      <div className="px-5 pt-5">
        <h3 className="text-sm font-semibold">Every test image</h3>
        <p className="mt-0.5 text-xs text-slate-500">Expected label from dataset/labels.json against the live decision</p>
      </div>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500">
            <tr>
              <th className="px-5 py-2 font-medium">Image</th>
              <th className="px-3 py-2 font-medium">Expected</th>
              <th className="px-3 py-2 font-medium">Actual</th>
              <th className="px-3 py-2 font-medium">Reported reasons</th>
              <th className="px-5 py-2 font-medium">Outcome</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((r) => {
              const ok = r.decision_correct && r.reason_correct
              return (
                <tr key={r.file} className="align-top">
                  <td className="px-5 py-3">
                    <div className="flex items-center gap-3">
                      <img src={imageUrl(r.corrected_url)} alt="" loading="lazy"
                           className="size-12 shrink-0 rounded-md bg-slate-100 object-cover" />
                      <div className="min-w-0">
                        <p className="truncate font-medium" title={r.file}>{r.file}</p>
                        <p className="text-xs text-slate-500">{r.description}</p>
                      </div>
                    </div>
                  </td>
                  <td className="px-3 py-3"><DecisionBadge decision={r.expected_decision} /></td>
                  <td className="px-3 py-3"><DecisionBadge decision={r.actual_decision} /></td>
                  <td className="px-3 py-3 font-mono text-xs text-slate-600">{r.actual_reasons.join(', ') || '—'}</td>
                  <td className="px-5 py-3">
                    <span className={`inline-flex items-center gap-1 text-xs font-medium ${ok ? 'text-emerald-700' : 'text-red-700'}`}>
                      {ok ? <CircleCheck className="size-3.5" aria-hidden /> : <CircleX className="size-3.5" aria-hidden />}
                      {ok ? 'Correct' : r.decision_correct ? 'Wrong reason' : 'Wrong decision'}
                    </span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

export default function Evaluation() {
  const [state, setState] = useState({ loading: true, data: null, error: null })

  const load = useCallback((refresh) => getEvaluation(refresh)
    .then((data) => setState({ loading: false, data, error: null }))
    .catch((err) => setState((s) => ({ ...s, loading: false, error: errorMessage(err) }))), [])

  const rerun = () => { setState((s) => ({ ...s, loading: true, error: null })); load(true) }

  // Initial load: state already starts as loading, so the effect only fetches.
  useEffect(() => { load(false) }, [load])

  const e = state.data
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-semibold"><FlaskConical className="size-5 text-slate-400" aria-hidden />Test evaluation</h2>
          <p className="mt-1 max-w-2xl text-sm text-slate-500">
            The labelled synthetic dataset run through the real inspection pipeline. All figures are computed on each run, not stored.
          </p>
        </div>
        <Button onClick={rerun} disabled={state.loading}>
          {state.loading ? <Spinner /> : <RefreshCw className="size-4" aria-hidden />} Re-run evaluation
        </Button>
      </div>

      {state.error && <Card className="border-red-200 bg-red-50 p-4 text-sm text-red-800">{state.error}</Card>}

      {state.loading && !e && (
        <Card className="flex items-center gap-3 p-6 text-sm text-slate-600" aria-live="polite">
          <Spinner className="size-5" /> Running every test image through the pipeline. This takes about 20 seconds the first time…
        </Card>
      )}

      {e && (
        <div className={`space-y-6 transition-opacity ${state.loading ? 'opacity-50' : ''}`}>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
            <Tile label="Test photos" value={e.total} sub={`${e.per_category ? Object.keys(e.per_category).length : 0} categories`} />
            <Tile label="Correct decisions" value={e.correct_decisions} sub={`${e.correct_accepts} accepts · ${e.correct_rejects} rejects`} />
            <Tile label="Incorrect decisions" value={e.incorrect_decisions} sub={`${e.false_accepts} false accepts · ${e.false_rejects} false rejects`} />
            <Tile label="Accuracy" value={`${e.accuracy_pct}%`} sub={`Right reason: ${e.reason_accuracy_pct}%`} />
          </div>

          <div className="grid items-start gap-4 lg:grid-cols-2">
            <ConfusionMatrix e={e} />
            <CategoryBars perCategory={e.per_category} />
          </div>

          {e.failures.length > 0 && (
            <Card className="border-red-200 p-5">
              <h3 className="flex items-center gap-2 text-sm font-semibold text-red-800"><Target className="size-4" aria-hidden />Failures</h3>
              <ul className="mt-2 space-y-1 text-sm">
                {e.failures.map((f) => (
                  <li key={f.file}><span className="font-medium">{f.file}</span>: expected {f.expected_decision}, got {f.actual_decision} ({f.actual_reasons.join(', ') || 'no reasons'})</li>
                ))}
              </ul>
            </Card>
          )}

          <ResultsTable rows={e.results} />

          <p className="flex items-start gap-2 text-xs text-slate-500">
            <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
            All test images are synthetic and fictional, generated by backend/dataset/generate.py. Synthetic results show the system
            behaves as designed; real phone photos are harder, so real-world accuracy should be measured on labelled customer photos.
            Run took {e.duration_s} s.
          </p>
        </div>
      )}
      <KycEvaluation />
    </div>
  )
}
