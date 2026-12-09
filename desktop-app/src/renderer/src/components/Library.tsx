import { BookOpen, FileText, Plus, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api } from '@/lib/api'
import { useCoverUrl } from './BookCover'
import { ACCEPTED } from '@/lib/importBook'
import type { Book, Coverage } from '@/lib/types'

interface Props {
  version: number
  onOpen: (id: number) => void
  onImport: (files: File[]) => void
}

const COVER_COLORS = ['#7c3aed', '#0e7490', '#b45309', '#be123c', '#15803d', '#1d4ed8', '#a16207', '#4338ca']

function progressOf(b: Book): number {
  if (!b.chapter_count) return 0
  return Math.round(((b.progress_chapter + b.progress_fraction) / b.chapter_count) * 100)
}

function Cover({ b }: { b: Book }) {
  const url = useCoverUrl(b.id, b.has_cover)
  return (
    <div
      className="relative flex aspect-[2/3] flex-col justify-between overflow-hidden rounded-lg p-4 text-white shadow-md transition-transform group-hover:-translate-y-1 group-hover:shadow-xl"
      style={{ background: COVER_COLORS[b.id % COVER_COLORS.length] }}
    >
      {url ? (
        <img src={url} alt="" className="absolute inset-0 h-full w-full object-cover" />
      ) : (
        <>
          <div className="absolute inset-y-0 left-0 w-2 bg-black/20" />
          <p className="line-clamp-5 font-serif text-lg font-semibold leading-snug">{b.title}</p>
        </>
      )}
      <div
        className={`relative mt-auto flex items-center justify-between gap-1 text-xs ${
          url ? '-mx-4 -mb-4 bg-gradient-to-t from-black/70 to-transparent px-4 pb-3 pt-6' : 'opacity-85'
        }`}
      >
        <span className="truncate">{b.author}</span>
        <span className="flex shrink-0 items-center gap-1 uppercase">
          {b.language && <span className="rounded bg-black/30 px-1">{b.language}</span>}
          <FileText size={12} />
          {b.format}
        </span>
      </div>
    </div>
  )
}

export default function Library({ version, onOpen, onImport }: Props) {
  const [books, setBooks] = useState<Book[] | null>(null)
  const [stats, setStats] = useState<{ learning: number; known: number } | null>(null)
  const [coverage, setCoverage] = useState<Record<number, Coverage>>({})
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => {
    api<Book[]>('/books').then(setBooks)
    api<{ learning: number; known: number }>('/vocab/stats').then(setStats)
    api<Record<number, Coverage>>('/books/coverage')
      .then(setCoverage)
      .catch(() => {})
  }, [version])

  const remove = async (b: Book) => {
    if (!confirm(`Remove "${b.title}" from your library? Saved words are kept.`)) return
    await api(`/books/${b.id}`, { method: 'DELETE' })
    setBooks((bs) => bs?.filter((x) => x.id !== b.id) ?? null)
  }

  return (
    <div className="thin-scroll h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl px-8 py-8">
        <div className="mb-8 flex items-end justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold">Library</h1>
            {stats && (
              <p className="mt-1 text-sm text-muted">
                <span className="mr-1 inline-block h-2 w-2 rounded-full bg-amber-400" />
                {stats.learning} learning · {stats.known} known words
              </p>
            )}
          </div>
          <button
            onClick={() => input.current?.click()}
            className="flex items-center gap-2 rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white shadow-sm hover:opacity-90"
          >
            <Plus size={16} /> Import book
          </button>
          <input
            ref={input}
            type="file"
            multiple
            accept={ACCEPTED.join(',')}
            className="hidden"
            onChange={(e) => {
              onImport([...(e.target.files ?? [])])
              e.target.value = ''
            }}
          />
        </div>

        {books && books.length === 0 && (
          <button
            onClick={() => input.current?.click()}
            className="flex w-full flex-col items-center gap-3 rounded-2xl border-2 border-dashed border-line py-24 text-muted hover:border-accent hover:text-ink"
          >
            <BookOpen size={40} />
            <p className="text-lg">Drop any e-book or document here</p>
            <p className="text-sm">
              .epub · .pdf · .docx · .fb2 · .txt · .md · .html · .rtf — or click to choose
            </p>
          </button>
        )}

        <div className="grid grid-cols-[repeat(auto-fill,minmax(170px,1fr))] gap-6">
          {books?.map((b) => {
            const pct = progressOf(b)
            const cov = coverage[b.id]
            return (
              <div key={b.id} className="group relative">
                <button onClick={() => onOpen(b.id)} className="block w-full text-left">
                  <Cover b={b} />
                  <div className="mt-2 h-1 overflow-hidden rounded bg-panel">
                    <div className="h-full bg-accent" style={{ width: `${pct}%` }} />
                  </div>
                  <p className="mt-1.5 truncate text-sm font-medium">{b.title}</p>
                  <p className="text-xs text-muted">
                    {pct}% · {Math.round(b.word_count / 1000)}k words
                  </p>
                  {cov && cov.saved > 0 && (
                    <p
                      className="mt-1 inline-block rounded-full bg-panel px-2 py-0.5 text-[11px] text-muted"
                      title="Lexical coverage: share of this book's words you are not currently learning"
                    >
                      <span className="font-medium text-ink">{cov.coverage}% known</span> · {cov.saved} words
                      saved
                    </p>
                  )}
                </button>
                <button
                  onClick={() => remove(b)}
                  title="Remove book"
                  className="absolute right-2 top-2 rounded-md bg-black/40 p-1.5 text-white opacity-0 transition-opacity hover:bg-black/60 group-hover:opacity-100"
                >
                  <Trash2 size={14} />
                </button>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
