import { Images, CircleCheck, CircleX, Percent } from 'lucide-react'
import { Card } from './ui'

/** Every number is derived from real inspection results passed in by App. */
function computeStats(results) {
  const total = results.length
  const accepted = results.filter((r) => r.decision !== 'REJECTED').length
  const corrected = results.filter((r) => r.decision === 'ACCEPTED_AFTER_CORRECTION').length
  return {
    total, accepted, corrected, rejected: total - accepted,
    rate: total ? (100 * accepted) / total : null,
  }
}

function Tile({ icon: Icon, label, value, sub, iconClass }) {
  return (
    <Card className="p-4 sm:p-5">
      <div className="flex items-center justify-between">
        <p className="text-sm text-slate-500">{label}</p>
        <Icon className={`size-4 ${iconClass}`} aria-hidden />
      </div>
      <p className="mt-2 text-2xl font-semibold tabular-nums sm:text-3xl">{value}</p>
      <p className="mt-1 h-4 text-xs text-slate-500">{sub}</p>
    </Card>
  )
}

export default function StatCards({ results }) {
  const s = computeStats(results)
  return (
    <section aria-label="Summary" className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
      <Tile icon={Images} label="Images inspected" value={s.total} iconClass="text-slate-400"
            sub={s.total ? 'Since the server started' : 'Upload a photo to begin'} />
      <Tile icon={CircleCheck} label="Accepted" value={s.accepted} iconClass="text-emerald-600"
            sub={s.corrected ? `${s.corrected} after orientation fix` : ''} />
      <Tile icon={CircleX} label="Rejected" value={s.rejected} iconClass="text-red-600"
            sub={s.rejected ? 'With a reason and a fix' : ''} />
      <Tile icon={Percent} label="Acceptance rate" iconClass="text-slate-400"
            value={s.rate === null ? '—' : `${s.rate.toFixed(0)}%`}
            sub={s.total ? `${s.accepted} of ${s.total} images` : ''} />
    </section>
  )
}
