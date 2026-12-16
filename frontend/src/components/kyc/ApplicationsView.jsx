import { useCallback, useEffect, useRef, useState } from 'react'
import { FolderOpen, Plus, ChevronRight } from 'lucide-react'
import {
  createApplication, deleteApplication, deleteDocument, errorMessage, getApplication, getWorkflows,
  listApplications, reprocessDocument, uploadDocument,
} from '../../api'
import { Button, Card, Spinner } from '../ui'
import { APP_STATUS, formatTime } from '../../lib/kyc'
import { StatusPill } from './ui'
import ApplicationReport from './ApplicationReport'
import DocumentDetail from './DocumentDetail'

const LAST_APP = 'pqg:last-application'      // only the opaque id is remembered, never personal data
let nextLocal = 0

function NewApplication({ workflows, onCreated }) {
  const [workflowId, setWorkflowId] = useState('')
  const [reference, setReference] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const chosen = workflowId || workflows[0]?.id || ''
  const wf = workflows.find((w) => w.id === chosen)

  const create = async (e) => {
    e.preventDefault()
    setBusy(true); setError(null)
    try {
      const app = await createApplication(chosen, reference.trim())
      setReference('')
      onCreated(app)
    } catch (err) { setError(errorMessage(err)) } finally { setBusy(false) }
  }

  return (
    <Card className="p-5">
      <h2 className="text-sm font-semibold">New application</h2>
      <form onSubmit={create} className="mt-3 space-y-3">
        <label className="block text-sm">
          <span className="text-slate-600">Workflow</span>
          <select value={chosen} onChange={(e) => setWorkflowId(e.target.value)}
                  className="mt-1 block w-full rounded-lg border-0 bg-white py-2 pr-8 pl-3 text-sm ring-1 ring-slate-300 ring-inset focus:ring-2 focus:ring-slate-900">
            {workflows.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
          </select>
        </label>
        {wf && (
          <ul className="space-y-1 text-xs text-slate-500">
            {wf.requirements.map((r) => (
              <li key={r.id}>
                <span className="font-medium text-slate-700">{r.label}:</span>{' '}
                {r.alternatives.filter((a) => a.supported).map((a) => a.name).join(' or ')}
              </li>
            ))}
          </ul>
        )}
        <label className="block text-sm">
          <span className="text-slate-600">Reference <span className="text-slate-400">(optional, no personal data)</span></span>
          <input value={reference} onChange={(e) => setReference(e.target.value)} maxLength={60} placeholder="e.g. Branch 12 walk-in"
                 className="mt-1 block w-full rounded-lg border-0 py-2 px-3 text-sm ring-1 ring-slate-300 ring-inset focus:ring-2 focus:ring-slate-900" />
        </label>
        {error && <p className="text-sm text-red-700">{error}</p>}
        <Button type="submit" variant="primary" className="w-full" disabled={busy || !chosen}>
          {busy ? <Spinner className="size-4 text-white" /> : <Plus className="size-4" aria-hidden />} Create application
        </Button>
      </form>
    </Card>
  )
}

function ApplicationList({ apps, selected, onSelect }) {
  if (!apps.length) return null
  return (
    <Card className="overflow-hidden">
      <h2 className="flex items-center gap-2 px-5 pt-4 pb-2 text-sm font-semibold">
        <FolderOpen className="size-4 text-slate-400" aria-hidden /> Applications
      </h2>
      <ul className="divide-y divide-slate-100">
        {apps.map((a) => (
          <li key={a.id}>
            <button type="button" onClick={() => onSelect(a.id)} aria-current={selected === a.id ? 'true' : undefined}
                    className={`flex w-full items-center gap-3 px-5 py-3 text-left hover:bg-slate-50 ${selected === a.id ? 'bg-slate-50' : ''}`}>
              <div className="min-w-0 flex-1">
                <p className="font-mono text-sm font-medium">{a.id}</p>
                <p className="truncate text-xs text-slate-500">
                  {a.reference ? `${a.reference} · ` : ''}{a.documents} document{a.documents === 1 ? '' : 's'} · {formatTime(a.created_at)}
                </p>
                <StatusPill meta={APP_STATUS[a.status]} className="mt-1.5" />
              </div>
              <ChevronRight className="size-4 shrink-0 text-slate-300" aria-hidden />
            </button>
          </li>
        ))}
      </ul>
    </Card>
  )
}

export default function ApplicationsView({ maxMb }) {
  const [workflows, setWorkflows] = useState([])
  const [apps, setApps] = useState([])
  const [selected, setSelected] = useState(() => localStorage.getItem(LAST_APP))
  const [report, setReport] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [pending, setPending] = useState([])       // uploads in progress / failed, for this application
  const [busyDoc, setBusyDoc] = useState(null)     // doc id being reprocessed / removed
  const [openDoc, setOpenDoc] = useState(null)
  const queue = useRef(Promise.resolve())          // uploads run one at a time, in order

  const refreshList = useCallback(() => listApplications().then(setApps).catch(() => {}), [])

  useEffect(() => {
    getWorkflows().then(setWorkflows).catch((e) => setLoadError(errorMessage(e)))
    refreshList()
  }, [refreshList])

  useEffect(() => {
    if (!selected) return
    let stale = false
    getApplication(selected)
      .then((r) => { if (!stale) { setReport(r); setLoadError(null) } })
      .catch((e) => {
        if (stale) return
        if (e?.response?.status === 404) { localStorage.removeItem(LAST_APP); setSelected(null); setReport(null) }
        else setLoadError(errorMessage(e))
      })
    return () => { stale = true }
  }, [selected])

  const select = useCallback((id) => {
    localStorage.setItem(LAST_APP, id)
    setPending([]); setOpenDoc(null); setReport(null)
    setSelected(id)
  }, [])

  const onCreated = (app) => { select(app.id); setReport(app); refreshList() }

  const applyReport = useCallback((r) => {
    setReport((cur) => (cur && cur.id !== r.id ? cur : r))   // ignore results for an app no longer shown
    refreshList()
  }, [refreshList])

  const enqueue = useCallback((appId, files, replaceId = null) => {
    const items = files.map((file) => ({ id: `up-${++nextLocal}`, file, fileName: file.name || 'camera-photo.jpg', replaceId, status: 'queued', progress: 0 }))
    setPending((p) => [...p, ...items])
    const patch = (id, change) => setPending((p) => p.map((i) => (i.id === id ? { ...i, ...change } : i)))
    for (const item of items) {
      queue.current = queue.current.then(async () => {
        patch(item.id, { status: 'uploading' })
        try {
          const res = await uploadDocument(appId, item.file, item.replaceId,
            (pct) => patch(item.id, pct < 100 ? { progress: pct } : { status: 'analysing' }))
          applyReport(res.application)
          setPending((p) => p.filter((i) => i.id !== item.id))
        } catch (err) {
          patch(item.id, { status: 'error', error: errorMessage(err) })
        }
      })
    }
  }, [applyReport])

  const docAction = async (docId, fn) => {
    setBusyDoc(docId)
    try { applyReport((await fn()).application) } catch (err) { setLoadError(errorMessage(err)) } finally { setBusyDoc(null) }
  }

  const removeApplication = async () => {
    await deleteApplication(report.id)
    localStorage.removeItem(LAST_APP)
    setSelected(null); setReport(null); setPending([])
    refreshList()
  }

  const closeDoc = useCallback(() => setOpenDoc(null), [])
  const opened = report?.documents.find((d) => d.id === openDoc)

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,4fr)_minmax(0,8fr)]">
      <div className="space-y-4 lg:sticky lg:top-24">
        <NewApplication workflows={workflows} onCreated={onCreated} />
        <ApplicationList apps={apps} selected={selected} onSelect={select} />
      </div>

      {/* On phones an open application comes first; the create form and list follow. */}
      <div className={`min-w-0 ${report ? 'order-first lg:order-none' : ''}`}>
        {loadError && <Card className="mb-4 border-red-200 bg-red-50 p-4 text-sm text-red-800">{loadError}</Card>}
        {report ? (
          <ApplicationReport
            report={report} maxMb={maxMb} pending={pending} busyDoc={busyDoc}
            onUpload={(files) => enqueue(report.id, files)}
            onReplace={(docId, file) => enqueue(report.id, [file], docId)}
            onReprocess={(docId) => docAction(docId, () => reprocessDocument(report.id, docId))}
            onRemove={(docId) => docAction(docId, () => deleteDocument(report.id, docId))}
            onDismiss={(id) => setPending((p) => p.filter((i) => i.id !== id))}
            onOpen={setOpenDoc}
            onDeleteApplication={removeApplication}
          />
        ) : selected ? (
          <Card className="flex items-center gap-3 p-6 text-sm text-slate-600"><Spinner /> Loading application…</Card>
        ) : (
          <div className="rounded-xl border border-dashed border-slate-300 px-6 py-16 text-center text-sm text-slate-500">
            Create an application, or pick one from the list, to start adding documents.
          </div>
        )}
      </div>

      {opened && <DocumentDetail doc={opened} onClose={closeDoc} />}
    </div>
  )
}
