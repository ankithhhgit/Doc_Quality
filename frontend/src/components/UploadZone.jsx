import { useRef, useState } from 'react'
import { Upload, Camera, ImagePlus } from 'lucide-react'
import { Button, Card } from './ui'

/**
 * Three ways in: drag-and-drop, a multi-file picker, and the phone camera.
 * `capture="environment"` asks mobile browsers to open the rear camera directly;
 * desktop browsers ignore it and show a normal file picker.
 */
export default function UploadZone({ onFiles, maxMb, title = 'Upload document photos', hint = 'Several at once is fine.', disabled = false }) {
  const [dragging, setDragging] = useState(false)
  const filesRef = useRef(null)
  const cameraRef = useRef(null)

  const take = (list) => {
    const files = Array.from(list || [])
    if (files.length) onFiles(files)
  }
  const onChange = (e) => {
    take(e.target.files)
    e.target.value = '' // allow choosing the same file again
  }

  return (
    <Card
      onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setDragging(false) }}
      onDrop={(e) => { e.preventDefault(); setDragging(false); take(e.dataTransfer.files) }}
      className={`border-2 border-dashed p-6 text-center transition-colors sm:p-10
        ${dragging ? 'border-slate-900 bg-slate-50' : 'border-slate-300'}`}
    >
      <div className="mx-auto grid size-12 place-items-center rounded-full bg-slate-100">
        <ImagePlus className="size-6 text-slate-600" aria-hidden />
      </div>
      <h2 className="mt-4 text-base font-semibold">{title}</h2>
      <p className="mt-1 text-sm text-slate-500">
        <span className="hidden sm:inline">Drag and drop images here, or choose files. </span>
        JPG or PNG, up to {maxMb} MB each. {hint}
      </p>
      <div className="mt-5 flex flex-col justify-center gap-2 sm:flex-row">
        <Button variant="primary" disabled={disabled} onClick={() => filesRef.current?.click()}>
          <Upload className="size-4" aria-hidden /> Choose files
        </Button>
        <Button disabled={disabled} onClick={() => cameraRef.current?.click()}>
          <Camera className="size-4" aria-hidden /> Take photo
        </Button>
      </div>
      <p className="mt-4 text-xs text-slate-400">
        Images are processed on this server only and never sent to third-party services.
      </p>
      <input ref={filesRef} type="file" multiple accept=".jpg,.jpeg,.png,image/jpeg,image/png"
             className="hidden" onChange={onChange} aria-label="Choose image files" />
      <input ref={cameraRef} type="file" accept="image/*" capture="environment"
             className="hidden" onChange={onChange} aria-label="Take a photo with the camera" />
    </Card>
  )
}
