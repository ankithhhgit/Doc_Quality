import { ShieldCheck, LayoutDashboard, FlaskConical, FolderCheck } from 'lucide-react'

const TABS = [
  { id: 'inspect', label: 'Inspect', icon: LayoutDashboard },
  { id: 'applications', label: 'Applications', icon: FolderCheck },
  { id: 'evaluation', label: 'Test evaluation', icon: FlaskConical },
]

function HealthPill({ health, error }) {
  let dot = 'bg-slate-300', text = 'Checking server…', title = ''
  if (error) {
    dot = 'bg-red-500'; text = 'Server offline'; title = error
  } else if (health) {
    const ocr = health.ocr?.available
    dot = ocr ? 'bg-emerald-500' : 'bg-amber-500'
    text = ocr ? `OCR ready · Tesseract ${health.ocr.version}` : 'OCR unavailable'
    title = ocr
      ? 'All processing runs locally on this server. Images are never sent to external services.'
      : `Quality checks still run, but text extraction is disabled: ${health.ocr?.error ?? ''}`
  }
  return (
    <span title={title} className="inline-flex items-center gap-2 rounded-full bg-slate-100 px-2.5 py-1 text-xs text-slate-600">
      <span className={`size-2 rounded-full ${dot}`} aria-hidden />
      <span className="sm:hidden">{error ? 'Offline' : health ? (health.ocr?.available ? 'OCR ready' : 'No OCR') : '…'}</span>
      <span className="hidden sm:inline">{text}</span>
    </span>
  )
}

export default function Header({ tab, onTab, health, healthError }) {
  return (
    <header className="z-30 border-b border-slate-200 bg-white/90 backdrop-blur sm:sticky sm:top-0">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-2.5 sm:px-6 sm:py-3">
        <div className="flex items-center gap-2.5">
          <div className="grid size-9 place-items-center rounded-lg bg-slate-900 text-white">
            <ShieldCheck className="size-5" aria-hidden />
          </div>
          <div className="leading-tight">
            <h1 className="text-[15px] font-semibold">Photo Quality Gate</h1>
            <p className="hidden text-xs text-slate-500 sm:block">Document photo inspection</p>
          </div>
        </div>
        <nav className="order-3 flex w-full gap-1 sm:order-none sm:w-auto" aria-label="Main">
          {TABS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => onTab(id)}
              aria-current={tab === id ? 'page' : undefined}
              className={`inline-flex flex-1 items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition-colors sm:flex-none
                ${tab === id ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
            >
              <Icon className="size-4" aria-hidden />
              {label}
            </button>
          ))}
        </nav>
        <div className="ml-auto">
          <HealthPill health={health} error={healthError} />
        </div>
      </div>
    </header>
  )
}
