import { Loader2, Upload } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import Discover from './components/Discover'
import Flashcards from './components/Flashcards'
import ImportModal from './components/ImportModal'
import Library from './components/Library'
import Reader from './components/Reader'
import SettingsPanel from './components/SettingsPanel'
import TitleBar, { type ViewName } from './components/TitleBar'
import VocabBank from './components/VocabBank'
import { SettingsProvider, useSettings } from './hooks/useSettings'
import { ACCEPTED, confirmImport, isSupported, previewBook, type ConfirmMeta } from './lib/importBook'
import type { BookPreview } from './lib/types'

type View = { name: Exclude<ViewName, 'reader'> } | { name: 'reader'; bookId: number }

function Shell() {
  const { settings, error, reload } = useSettings()
  const [view, setView] = useState<View>({ name: 'library' })
  const [title, setTitle] = useState<string>()
  const [showSettings, setShowSettings] = useState(false)
  const [libraryVersion, setLibraryVersion] = useState(0)
  const [dragging, setDragging] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)
  const [toast, setToast] = useState<{ msg: string; error?: boolean } | null>(null)
  const dragDepth = useRef(0)
  // Parsed files waiting for the user to confirm title / author / languages.
  const [queue, setQueue] = useState<BookPreview[]>([])
  const [confirming, setConfirming] = useState(false)
  const imported = useRef<number[]>([])

  useEffect(() => {
    if (!toast) return
    const t = setTimeout(() => setToast(null), 4500)
    return () => clearTimeout(t)
  }, [toast])

  const finishImports = useCallback(() => {
    const ids = imported.current
    imported.current = []
    setLibraryVersion((v) => v + 1)
    if (ids.length === 1) setView({ name: 'reader', bookId: ids[0] })
    else if (ids.length > 1) setToast({ msg: `${ids.length} books imported.` })
  }, [])

  const importFiles = useCallback(
    async (files: File[]) => {
      const supported = files.filter((f) => isSupported(f.name))
      if (!supported.length) {
        setToast({ msg: `Supported formats: ${ACCEPTED.join(' ')}`, error: true })
        return
      }
      const previews: BookPreview[] = []
      for (const f of supported) {
        try {
          setBusy(`${f.name}: starting…`)
          const r = await previewBook(f, (m) => setBusy(`${f.name}: ${m}`))
          if (r.kind === 'preview') previews.push(r.data)
          else imported.current.push(r.data.id) // pdf.js fallback saved directly
        } catch (e) {
          setToast({ msg: `${f.name}: ${(e as Error).message}`, error: true })
        }
      }
      setBusy(null)
      if (previews.length) setQueue((q) => [...q, ...previews])
      else finishImports()
    },
    [finishImports],
  )

  const nextInQueue = useCallback(() => {
    setQueue((q) => {
      const rest = q.slice(1)
      if (!rest.length) setTimeout(finishImports, 0)
      return rest
    })
  }, [finishImports])

  const confirmCurrent = async (meta: ConfirmMeta) => {
    const current = queue[0]
    if (!current) return
    setConfirming(true)
    try {
      const book = await confirmImport(current.upload_id, meta)
      imported.current.push(book.id)
    } catch (e) {
      setToast({ msg: `${meta.title}: ${(e as Error).message}`, error: true })
    } finally {
      setConfirming(false)
      nextInQueue()
    }
  }

  // The whole window is a drop target.
  const onDragEnter = (e: React.DragEvent) => {
    if (!e.dataTransfer.types.includes('Files')) return
    dragDepth.current++
    setDragging(true)
  }
  const onDragLeave = () => {
    dragDepth.current = Math.max(0, dragDepth.current - 1)
    if (!dragDepth.current) setDragging(false)
  }
  const onDrop = (e: React.DragEvent) => {
    e.preventDefault()
    dragDepth.current = 0
    setDragging(false)
    importFiles([...e.dataTransfer.files])
  }

  if (!settings) {
    return (
      <div className="flex h-full flex-col">
        <TitleBar view="library" onNavigate={() => {}} onSettings={() => {}} />
        <div className="flex flex-1 flex-col items-center justify-center gap-3 text-muted">
          {error ? (
            <>
              <p>Could not reach the local engine: {error}</p>
              <button className="rounded-md bg-panel px-3 py-1.5 text-ink" onClick={reload}>
                Retry
              </button>
            </>
          ) : (
            <>
              <Loader2 className="animate-spin" />
              <p>Starting the local engine…</p>
            </>
          )}
        </div>
      </div>
    )
  }

  return (
    <div
      className="relative flex h-full flex-col"
      onDragEnter={onDragEnter}
      onDragLeave={onDragLeave}
      onDragOver={(e) => e.preventDefault()}
      onDrop={onDrop}
    >
      <TitleBar
        view={view.name}
        title={view.name === 'reader' ? title : undefined}
        onNavigate={(name) => setView({ name })}
        onSettings={() => setShowSettings((s) => !s)}
      />
      <main className="relative min-h-0 flex-1">
        {view.name === 'library' && (
          <Library
            version={libraryVersion}
            onOpen={(id) => setView({ name: 'reader', bookId: id })}
            onImport={importFiles}
          />
        )}
        {view.name === 'reader' && (
          <Reader
            key={view.bookId}
            bookId={view.bookId}
            onTitle={setTitle}
            onClose={() => setView({ name: 'library' })}
          />
        )}
        {view.name === 'discover' && (
          <Discover
            onOpen={(id) => setView({ name: 'reader', bookId: id })}
            onInstalled={() => setLibraryVersion((v) => v + 1)}
          />
        )}
        {view.name === 'vocab' && <VocabBank />}
        {view.name === 'flashcards' && <Flashcards />}
      </main>

      {showSettings && <SettingsPanel onClose={() => setShowSettings(false)} />}

      {queue[0] && (
        <ImportModal
          key={queue[0].upload_id}
          preview={queue[0]}
          remaining={queue.length - 1}
          busy={confirming}
          onConfirm={confirmCurrent}
          onSkip={nextInQueue}
        />
      )}

      {dragging && (
        <div className="pointer-events-none absolute inset-0 z-50 flex items-center justify-center bg-black/30 backdrop-blur-[2px]">
          <div className="flex flex-col items-center gap-3 rounded-2xl border-2 border-dashed border-accent bg-paper px-14 py-10 text-ink shadow-2xl">
            <Upload size={36} className="text-accent" />
            <p className="text-lg font-medium">Drop to add to your library</p>
            <p className="text-sm text-muted">.epub · .pdf · .docx · .fb2 · .txt · .md · .html · .rtf</p>
          </div>
        </div>
      )}

      {(busy || toast) && (
        <div
          className={`pop-in absolute bottom-5 left-1/2 z-50 flex -translate-x-1/2 items-center gap-2 rounded-lg px-4 py-2.5 text-sm shadow-xl ${
            toast?.error && !busy ? 'bg-red-600 text-white' : 'bg-ink text-paper'
          }`}
        >
          {busy && <Loader2 size={15} className="animate-spin" />}
          {busy ?? toast?.msg}
        </div>
      )}
    </div>
  )
}

export default function App() {
  return (
    <SettingsProvider>
      <Shell />
    </SettingsProvider>
  )
}
