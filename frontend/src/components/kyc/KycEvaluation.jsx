import { useCallback, useEffect, useState } from 'react'
import { IdCard, RefreshCw, Info } from 'lucide-react'
import { errorMessage, getKycEvaluation } from '../../api'
import { Button, Card, Spinner } from '../ui'
import { APP_STATUS, DOC_STATUS } from '../../lib/kyc'
import { StatusPill } from './ui'

const frac = (m) => (m?.denominator ? `${m.numerator}/${m.denominator}` : '—')
const pct = (m) => (m?.value == null ? '—' : `${Math.round(m.value * 1000) / 10}%`)

function Tile({ label, value, sub }) {
  return (
    <Card className="p-4">
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-slate-500">{sub}</p>}
    </Card>
  )
}

/** Accepted / sent to review / rejected, for the items that should have been accepted and those that should not. */
function OutcomeTable({ title, far, frr, review }) {
  return (
    <Card className="p-5">
      <h3 className="text-sm font-semibold">{title}</h3>
      <dl className="mt-3 divide-y divide-slate-100 text-sm">
        <div className="flex justify-between py-1.5"><dt className="text-slate-600">False acceptance (should not pass, passed)</dt><dd className="tabular-nums">{frac(far)} · {pct(far)}</dd></div>
        <div className="flex justify-between py-1.5"><dt className="text-slate-600">False rejection (should pass, rejected)</dt><dd className="tabular-nums">{frac(frr)} · {pct(frr)}</dd></div>
        <div className="flex justify-between py-1.5"><dt className="text-slate-600">Sent to manual review (should pass)</dt><dd className="tabular-nums">{frac(review)} · {pct(review)}</dd></div>
      </dl>
    </Card>
  )
}

function DocTable({ rows }) {
  return (
    <Card className="overflow-hidden">
      <h3 className="px-5 pt-4 pb-2 text-sm font-semibold">Every test document</h3>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500">
            <tr>
              <th className="px-5 py-2 font-medium">Image</th><th className="px-3 py-2 font-medium">Expected</th>
              <th className="px-3 py-2 font-medium">Result</th><th className="px-5 py-2 text-right font-medium">Fields right</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((r) => {
              const right = r.fields.filter((f) => f.correct).length
              const silent = r.fields.filter((f) => f.silent_error).length
              return (
                <tr key={r.file} className="align-top">
                  <td className="px-5 py-2.5"><p className="font-medium">{r.file}</p><p className="text-xs text-slate-500">{r.description}</p></td>
                  <td className="px-3 py-2.5"><StatusPill meta={DOC_STATUS[r.expected_status]} /></td>
                  <td className="px-3 py-2.5">
                    <StatusPill meta={DOC_STATUS[r.predicted_status]} />
                    {r.predicted_status !== r.expected_status && <p className="mt-1 max-w-72 text-xs text-slate-500">{r.explanation}</p>}
                  </td>
                  <td className="px-5 py-2.5 text-right tabular-nums">
                    {r.fields.length ? `${right}/${r.fields.length}` : '—'}
                    {silent > 0 && <p className="text-xs text-red-700">{silent} silent error{silent > 1 ? 's' : ''}</p>}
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

function AppTable({ rows }) {
  return (
    <Card className="overflow-hidden">
      <h3 className="px-5 pt-4 pb-2 text-sm font-semibold">Every test application</h3>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs text-slate-500">
            <tr>
              <th className="px-5 py-2 font-medium">Scenario</th><th className="px-3 py-2 font-medium">Expected</th>
              <th className="px-3 py-2 font-medium">Result</th><th className="px-5 py-2 font-medium">Mismatches flagged</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((r) => (
              <tr key={r.id} className="align-top">
                <td className="px-5 py-2.5"><p className="font-medium">{r.description}</p><p className="text-xs text-slate-500">{r.documents.join(' + ')}</p></td>
                <td className="px-3 py-2.5"><StatusPill meta={APP_STATUS[r.expected_status]} /></td>
                <td className="px-3 py-2.5"><StatusPill meta={APP_STATUS[r.predicted_status]} /></td>
                <td className="px-5 py-2.5 text-xs text-slate-600">
                  {r.predicted_mismatches.join(', ') || 'none'}
                  {r.expected_mismatches.join() !== r.predicted_mismatches.join() && <span className="block text-red-700">expected: {r.expected_mismatches.join(', ') || 'none'}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

export default function KycEvaluation() {
  const [state, setState] = useState({ loading: true, data: null, error: null })
  const load = useCallback((refresh) => {
    getKycEvaluation(refresh)
      .then((data) => setState({ loading: false, data, error: null }))
      .catch((err) => setState((s) => ({ ...s, loading: false, error: errorMessage(err) })))
  }, [])
  useEffect(() => { load(false) }, [load])
  const rerun = () => { setState((s) => ({ ...s, loading: true, error: null })); load(true) }

  const e = state.data
  const m = e?.metrics
  return (
    <section className="space-y-6 border-t border-slate-200 pt-8" aria-labelledby="kyc-eval">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="kyc-eval" className="flex items-center gap-2 text-lg font-semibold"><IdCard className="size-5 text-slate-400" aria-hidden />KYC layer evaluation</h2>
          <p className="mt-1 max-w-2xl text-sm text-slate-500">
            Labelled synthetic Indian documents and multi-document applications, run through quality checks, field extraction and the workflow rules.
          </p>
        </div>
        <Button onClick={rerun} disabled={state.loading}>
          {state.loading ? <Spinner /> : <RefreshCw className="size-4" aria-hidden />} Re-run KYC evaluation
        </Button>
      </div>

      {state.error && <Card className="border-red-200 bg-red-50 p-4 text-sm text-red-800">{state.error}</Card>}
      {state.loading && !e && (
        <Card className="flex items-center gap-3 p-6 text-sm text-slate-600" aria-live="polite">
          <Spinner className="size-5" /> Reading every test document. This takes about 30 seconds the first time…
        </Card>
      )}

      {e && (
        <div className={`space-y-6 transition-opacity ${state.loading ? 'opacity-50' : ''}`}>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
            <Tile label="Field extraction" value={pct(m.field_extraction_accuracy)} sub={`${frac(m.field_extraction_accuracy)} labelled fields read correctly`} />
            <Tile label="Silent field errors" value={frac(m.silent_field_errors)} sub="wrong value presented as reliable" />
            <Tile label="Completeness judged right" value={pct(m.completeness_accuracy)} sub={frac(m.completeness_accuracy)} />
            <Tile label="Cross-document checks" value={pct(m.cross_document_accuracy)} sub={`${frac(m.cross_document_accuracy)} field comparisons`} />
          </div>
          <div className="grid items-start gap-4 lg:grid-cols-2">
            <OutcomeTable title={`Documents (${e.dataset.documents})`} far={m.document_false_acceptance_rate}
                          frr={m.document_false_rejection_rate} review={m.document_manual_review_rate} />
            <OutcomeTable title={`Applications (${e.dataset.applications})`} far={m.application_false_acceptance_rate}
                          frr={m.application_false_rejection_rate} review={m.application_manual_review_rate} />
          </div>
          <DocTable rows={e.documents} />
          <AppTable rows={e.applications} />
          <p className="flex items-start gap-2 text-xs text-slate-500">
            <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
            {e.caveat} Wrong fields sent to review: {frac(m.wrong_fields_flagged_for_review)}. Run took {e.elapsed_s} s.
          </p>
        </div>
      )}
    </section>
  )
}
