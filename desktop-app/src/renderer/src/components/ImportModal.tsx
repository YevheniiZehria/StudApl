import { FileText, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useSettings } from '@/hooks/useSettings'
import type { ConfirmMeta } from '@/lib/importBook'
import { LANGS } from '@/lib/languages'
import type { BookPreview } from '@/lib/types'

interface Props {
  preview: BookPreview
  /** Files still waiting after this one */
  remaining: number
  busy: boolean
  onConfirm: (meta: ConfirmMeta) => void
  onSkip: () => void
}

const inputCls =
  'w-full rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm text-ink outline-none focus:border-accent'

function LangSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const known = value in LANGS
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} className={inputCls}>
      {!known && value && <option value={value}>{value.toUpperCase()}</option>}
      {Object.entries(LANGS).map(([c, n]) => (
        <option key={c} value={c}>
          {n}
        </option>
      ))}
    </select>
  )
}

export default function ImportModal({ preview, remaining, busy, onConfirm, onSkip }: Props) {
  const { settings } = useSettings()
  const [meta, setMeta] = useState<ConfirmMeta>({
    title: preview.title,
    author: preview.author,
    language: preview.language || settings!.src_lang,
    target_language: settings!.tgt_lang,
  })

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && !busy && onSkip()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [busy, onSkip])

  const set = (patch: Partial<ConfirmMeta>) => setMeta((m) => ({ ...m, ...patch }))

  return (
    <div className="absolute inset-0 z-50 flex items-center justify-center bg-black/30 backdrop-blur-[2px]">
      <form
        className="pop-in w-[440px] rounded-2xl border border-line bg-paper p-6 text-ink shadow-2xl"
        onSubmit={(e) => {
          e.preventDefault()
          if (meta.title.trim()) onConfirm({ ...meta, title: meta.title.trim(), author: meta.author.trim() })
        }}
      >
        <div className="mb-4 flex items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">Import book</h2>
            <p className="mt-0.5 flex items-center gap-1.5 text-xs text-muted">
              <FileText size={12} />
              <span className="uppercase">{preview.format}</span> · {preview.chapter_count} chapters ·{' '}
              {preview.word_count.toLocaleString()} words
              {remaining > 0 && <> · {remaining} more queued</>}
            </p>
          </div>
          <button
            type="button"
            onClick={onSkip}
            className="rounded-md p-1 text-muted hover:bg-panel"
            title="Skip"
          >
            <X size={16} />
          </button>
        </div>

        <div className="space-y-3">
          <label className="block text-sm">
            <span className="mb-1 block text-muted">Title</span>
            <input
              autoFocus
              value={meta.title}
              onChange={(e) => set({ title: e.target.value })}
              className={inputCls}
            />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block text-muted">Author</span>
            <input
              value={meta.author}
              onChange={(e) => set({ author: e.target.value })}
              className={inputCls}
            />
          </label>
          <div className="grid grid-cols-2 gap-3">
            <label className="block text-sm">
              <span className="mb-1 block text-muted">Book language</span>
              <LangSelect value={meta.language} onChange={(v) => set({ language: v })} />
            </label>
            <label className="block text-sm">
              <span className="mb-1 block text-muted">Translate into</span>
              <LangSelect value={meta.target_language} onChange={(v) => set({ target_language: v })} />
            </label>
          </div>
        </div>

        <div className="mt-6 flex justify-end gap-2">
          <button
            type="button"
            onClick={onSkip}
            disabled={busy}
            className="rounded-lg px-4 py-2 text-sm text-muted hover:bg-panel hover:text-ink disabled:opacity-50"
          >
            {remaining > 0 ? 'Skip' : 'Cancel'}
          </button>
          <button
            type="submit"
            disabled={busy || !meta.title.trim()}
            className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white shadow-sm hover:opacity-90 disabled:opacity-50"
          >
            {busy ? 'Importing…' : 'Import'}
          </button>
        </div>
      </form>
    </div>
  )
}
