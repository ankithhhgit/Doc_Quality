import { useCallback, useEffect, useRef, useState } from 'react'
import { Trash2 } from 'lucide-react'
import { getHealth, getResults, inspectImage, errorMessage } from './api'
import Header from './components/Header'
import StatCards from './components/StatCards'
import UploadZone from './components/UploadZone'
import ResultCard from './components/ResultCard'
import ResultDetail from './components/ResultDetail'
import Evaluation from './components/Evaluation'
import ApplicationsView from './components/kyc/ApplicationsView'
import { Button } from './components/ui'
import { isAccepted } from './lib/status'

const MAX_PARALLEL = 3                       // uploads in flight at once
const ALLOWED_EXT = ['.jpg', '.jpeg', '.png']

let nextId = 0
const newId = () => `local-${++nextId}`

/** Fast client-side check so obvious mistakes fail instantly. The server re-validates everything. */
function clientValidate(file, maxMb) {
  const name = file.name.toLowerCase()
  const extOk = ALLOWED_EXT.some((e) => name.endsWith(e))
  // Camera captures may arrive without a usable name; then trust the MIME type.
  const typeOk = ['image/jpeg', 'image/png'].includes(file.type)
  if (!extOk && !typeOk) return 'Unsupported file type. Upload a JPG, JPEG or PNG image.'
  if (file.size > maxMb * 1024 * 1024) return `File is larger than the ${maxMb} MB limit.`
  if (file.size === 0) return 'The file is empty.'
  return null
}

const FILTERS = [
  { id: 'all', label: 'All', test: () => true },
  { id: 'accepted', label: 'Accepted', test: (i) => i.result && isAccepted(i.result.decision) },
  { id: 'rejected', label: 'Rejected', test: (i) => i.result?.decision === 'REJECTED' },
]

export default function App() {
  const [tab, setTab] = useState('inspect')
  const [health, setHealth] = useState(null)
  const [healthError, setHealthError] = useState(null)
  const [items, setItems] = useState([])     // newest first
  const [filter, setFilter] = useState('all')
  const [openId, setOpenId] = useState(null)

  const files = useRef(new Map())            // localId -> File (kept out of React state)
  const queue = useRef([])
  const active = useRef(0)

  const update = useCallback((id, patch) =>
    setItems((list) => list.map((i) => (i.id === id ? { ...i, ...patch } : i))), [])

  // ---- initial load: server health + results already inspected (in-memory on the server) ----
  useEffect(() => {
    getHealth().then(setHealth).catch((e) => setHealthError(errorMessage(e)))
    getResults()
      .then(({ items: saved }) => setItems((cur) => [
        ...cur,
        ...saved.filter((r) => !cur.some((i) => i.result?.id === r.id))
          .map((r) => ({ id: newId(), fileName: r.filename, status: 'done', result: r })),
      ]))
      .catch(() => { /* health pill already reports an offline server */ })
  }, [])

  // ---- upload queue: at most MAX_PARALLEL requests in flight ----
  const pump = useCallback(function pumpQueue() {
    while (active.current < MAX_PARALLEL && queue.current.length) {
      const id = queue.current.shift()
      const file = files.current.get(id)
      if (!file) continue                    // removed while waiting
      active.current += 1
      update(id, { status: 'uploading', progress: 0, error: null })
      inspectImage(file, (p) => update(id, p < 100 ? { progress: p } : { status: 'analysing' }))
        .then((result) => update(id, { status: 'done', result }))
        .catch((err) => update(id, { status: 'error', error: errorMessage(err) }))
        .finally(() => { active.current -= 1; pumpQueue() })
    }
  }, [update])

  const addFiles = useCallback((list) => {
    const maxMb = health?.limits?.max_upload_mb ?? 10
    const created = list.map((file) => {
      const id = newId()
      const problem = clientValidate(file, maxMb)
      const isImage = ['image/jpeg', 'image/png'].includes(file.type)
      if (!problem) { files.current.set(id, file); queue.current.push(id) }
      return {
        id, fileName: file.name || 'camera-photo.jpg',
        previewUrl: isImage ? URL.createObjectURL(file) : null,
        status: problem ? 'error' : 'queued', error: problem,
        retryable: !problem,                 // client-rejected files can't be retried as-is
      }
    })
    setItems((cur) => [...created.reverse(), ...cur])
    setTab('inspect')
    pump()
  }, [health, pump])

  // Stable identity: ResultDetail's keyboard/focus effect depends on it.
  const closeDetail = useCallback(() => setOpenId(null), [])

  const retry = (id) => { queue.current.push(id); update(id, { status: 'queued', error: null }); pump() }

  const remove = (id) => {
    setItems((cur) => {
      const it = cur.find((i) => i.id === id)
      if (it?.previewUrl) URL.revokeObjectURL(it.previewUrl)
      return cur.filter((i) => i.id !== id)
    })
    files.current.delete(id)
  }

  const clearFinished = () => items.filter((i) => i.status === 'done' || i.status === 'error').forEach((i) => remove(i.id))

  const done = items.filter((i) => i.status === 'done')
  const visible = items.filter(FILTERS.find((f) => f.id === filter).test)
  const opened = items.find((i) => i.id === openId)?.result

  return (
    <div className="min-h-dvh">
      <Header tab={tab} onTab={setTab} health={health} healthError={healthError} />

      <main className="mx-auto max-w-6xl px-4 py-6 sm:px-6 sm:py-8">
        {tab === 'inspect' ? (
          <div className="space-y-6">
            <StatCards results={done.map((i) => i.result)} />

            <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
              <div className="lg:sticky lg:top-24">
                <UploadZone onFiles={addFiles} maxMb={health?.limits?.max_upload_mb ?? 10} />
              </div>

              <section aria-label="Results" className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="inline-flex rounded-lg bg-slate-100 p-0.5 text-sm" role="group" aria-label="Filter results">
                    {FILTERS.map((f) => (
                      <button key={f.id} type="button" onClick={() => setFilter(f.id)} aria-pressed={filter === f.id}
                              className={`rounded-md px-3 py-1.5 ${filter === f.id ? 'bg-white font-medium shadow-sm' : 'text-slate-600'}`}>
                        {f.label} <span className="text-slate-400 tabular-nums">{items.filter(f.test).length}</span>
                      </button>
                    ))}
                  </div>
                  {items.length > 0 && (
                    <Button variant="ghost" className="py-1.5! text-xs" onClick={clearFinished}>
                      <Trash2 className="size-3.5" aria-hidden /> Clear list
                    </Button>
                  )}
                </div>

                {visible.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-slate-300 px-6 py-12 text-center text-sm text-slate-500">
                    {items.length === 0 ? 'Results will appear here as each photo is inspected.' : 'No results match this filter.'}
                  </div>
                ) : (
                  visible.map((item) => (
                    <ResultCard key={item.id} item={item}
                                onOpen={() => setOpenId(item.id)} onRetry={() => retry(item.id)} onRemove={() => remove(item.id)} />
                  ))
                )}
              </section>
            </div>
          </div>
        ) : tab === 'applications' ? (
          <ApplicationsView maxMb={health?.limits?.max_upload_mb ?? 10} />
        ) : (
          <Evaluation />
        )}
      </main>

      {opened && <ResultDetail result={opened} onClose={closeDetail} />}
    </div>
  )
}
