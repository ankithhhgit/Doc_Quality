/**
 * KYC status vocabulary. Same rule as lib/status.js: colour + icon + label,
 * never colour alone. Tones map onto the existing palette:
 * good = emerald, review = amber, action/fail = red, neutral = slate.
 */
import {
  CircleCheck, CircleX, TriangleAlert, CircleQuestionMark, FileWarning, FileX, ScanSearch,
  ShieldCheck, Hourglass, UserSearch, Ban, CircleDashed, CircleMinus, Copy,
} from 'lucide-react'

const TONE = {
  good: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20',
  review: 'bg-amber-50 text-amber-800 ring-amber-600/25',
  bad: 'bg-red-50 text-red-700 ring-red-600/20',
  neutral: 'bg-slate-100 text-slate-700 ring-slate-500/20',
}
export const TONE_TEXT = { good: 'text-emerald-600', review: 'text-amber-600', bad: 'text-red-600', neutral: 'text-slate-400' }

export const APP_STATUS = {
  READY_FOR_VERIFICATION: { label: 'Ready for verification', icon: ShieldCheck, tone: 'good' },
  NEEDS_REVIEW: { label: 'Needs review', icon: UserSearch, tone: 'review' },
  ACTION_REQUIRED: { label: 'Action required', icon: TriangleAlert, tone: 'bad' },
  VALIDATION_FAILED: { label: 'Validation failed', icon: Ban, tone: 'bad' },
  INCOMPLETE: { label: 'Incomplete', icon: Hourglass, tone: 'neutral' },
}

export const DOC_STATUS = {
  DOCUMENT_COMPLETE: { label: 'Complete', icon: CircleCheck, tone: 'good' },
  NEEDS_REVIEW: { label: 'Needs review', icon: UserSearch, tone: 'review' },
  EXTRACTION_INCOMPLETE: { label: 'Information missing', icon: FileWarning, tone: 'bad' },
  VALIDATION_FAILED: { label: 'Validation failed', icon: Ban, tone: 'bad' },
  QUALITY_FAILED: { label: 'Photo rejected', icon: FileX, tone: 'bad' },
  DOCUMENT_UNIDENTIFIED: { label: 'Not recognised', icon: ScanSearch, tone: 'bad' },
}

export const FIELD_STATUS = {
  extracted: { label: 'Extracted', icon: CircleCheck, tone: 'good' },
  low_confidence: { label: 'Low confidence', icon: TriangleAlert, tone: 'review' },
  ambiguous: { label: 'Ambiguous', icon: CircleQuestionMark, tone: 'review' },
  invalid_format: { label: 'Invalid format', icon: CircleX, tone: 'bad' },
  unreadable: { label: 'Unreadable', icon: FileWarning, tone: 'bad' },
  missing: { label: 'Missing', icon: CircleMinus, tone: 'neutral' },
}

export const REQ_STATUS = {
  satisfied: { label: 'Satisfied', icon: CircleCheck, tone: 'good' },
  needs_review: { label: 'Needs review', icon: UserSearch, tone: 'review' },
  missing_fields: { label: 'Page missing', icon: FileWarning, tone: 'bad' },
  action_required: { label: 'Re-upload needed', icon: TriangleAlert, tone: 'bad' },
  ineligible: { label: 'Not eligible', icon: Ban, tone: 'bad' },
  validation_failed: { label: 'Validation failed', icon: Ban, tone: 'bad' },
  missing: { label: 'Not provided', icon: CircleDashed, tone: 'neutral' },
}

export const CONSISTENCY = {
  match: { label: 'Match', icon: CircleCheck, tone: 'good' },
  minor_variation: { label: 'Minor variation', icon: CircleCheck, tone: 'neutral' },
  not_comparable: { label: 'Not comparable', icon: CircleMinus, tone: 'neutral' },
  mismatch: { label: 'Mismatch', icon: TriangleAlert, tone: 'review' },
  different: { label: 'Different', icon: CircleMinus, tone: 'neutral' },
}

export const DUPLICATE = { label: 'Duplicate', icon: Copy, tone: 'neutral' }

export const FIELD_NAMES = { name: 'Name', dob: 'Date of birth', father_name: "Father's / relative's name", address: 'Address' }

export const badgeClass = (tone) => TONE[tone] || TONE.neutral

/** "2005-05-12" -> "12 May 2005" (dates are shown in the Indian day-month order). */
export function formatDate(iso) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso || '')) return iso
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })
}

export const formatTime = (ts) => new Date(ts * 1000).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })
