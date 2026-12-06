import { Check, ChevronDown, GraduationCap, Search, Trash2, Volume2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useSettings } from '@/hooks/useSettings'
import { useTTS } from '@/hooks/useTTS'
import { api } from '@/lib/api'
import type { Status, Word } from '@/lib/types'
import Highlighted from './Highlighted'

type Filter = 'all' | Status

export default function VocabBank() {
  const { settings } = useSettings()
  const speak = useTTS(settings!.src_lang)
  const [words, setWords] = useState<Word[] | null>(null)
  const [filter, setFilter] = useState<Filter>('all')
  const [q, setQ] = useState('')
  const [open, setOpen] = useState<number | null>(null)

  useEffect(() => {
    const t = setTimeout(() => {
      const params = new URLSearchParams({ q })
      if (filter !== 'all') params.set('status', filter)
      api<Word[]>(`/vocab?${params}`).then(setWords)
    }, 150)
    return () => clearTimeout(t)
  }, [filter, q])

  const setStatus = async (w: Word, status: Status) => {
    await api(`/vocab/${w.id}`, { method: 'PATCH', json: { status } })
    setWords((ws) =>
      (ws ?? [])
        .map((x) => (x.id === w.id ? { ...x, status } : x))
        .filter((x) => filter === 'all' || x.status === filter),
    )
  }

  const remove = async (w: Word) => {
    await api(`/vocab/${w.id}`, { method: 'DELETE' })
    setWords((ws) => ws?.filter((x) => x.id !== w.id) ?? null)
  }

  return (
    <div className="thin-scroll h-full overflow-y-auto">
      <div className="mx-auto max-w-4xl px-8 py-8">
        <h1 className="text-2xl font-semibold">Vocabulary</h1>
        <div className="mt-5 flex flex-wrap items-center gap-3">
          <div className="flex rounded-lg bg-panel p-1 text-sm">
            {(['all', 'learning', 'known'] as const).map((f) => (
              <button
                key={f}
                onClick={() => setFilter(f)}
                className={`rounded-md px-3 py-1 capitalize ${
                  filter === f ? 'bg-paper font-medium text-ink shadow-sm' : 'text-muted'
                }`}
              >
                {f}
              </button>
            ))}
          </div>
          <div className="flex flex-1 items-center gap-2 rounded-lg border border-line px-3 py-1.5">
            <Search size={15} className="text-muted" />
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Search words or translations"
              className="flex-1 bg-transparent text-sm outline-none placeholder:text-muted"
            />
          </div>
          {words && <span className="text-sm text-muted">{words.length} words</span>}
        </div>

        {words?.length === 0 && (
          <p className="mt-16 text-center text-muted">
            No words yet. Click any word while reading and it will be saved here with its sentence.
          </p>
        )}

        <ul className="mt-5 divide-y divide-line">
          {words?.map((w) => (
            <li key={w.id} className="py-3">
              <div className="flex items-center gap-3">
                <span
                  className={`h-2 w-2 shrink-0 rounded-full ${w.status === 'learning' ? 'bg-amber-400' : 'bg-emerald-500'}`}
                  title={w.status}
                />
                <button
                  onClick={() => setOpen(open === w.id ? null : w.id)}
                  className="flex min-w-0 flex-1 items-baseline gap-3 text-left"
                >
                  <span className="font-semibold">{w.lemma}</span>
                  {w.ipa && <span className="hidden font-mono text-xs text-muted sm:inline">/{w.ipa}/</span>}
                  <span className="truncate text-sm text-accent">{w.translation}</span>
                  <ChevronDown
                    size={14}
                    className={`ml-auto shrink-0 text-muted transition-transform ${open === w.id ? 'rotate-180' : ''}`}
                  />
                </button>
                <button
                  onClick={() => speak(w.lemma)}
                  className="rounded p-1.5 text-muted hover:bg-panel hover:text-ink"
                >
                  <Volume2 size={15} />
                </button>
                {w.status === 'learning' ? (
                  <button
                    onClick={() => setStatus(w, 'known')}
                    title="Mark as known"
                    className="rounded p-1.5 text-muted hover:bg-panel hover:text-emerald-600"
                  >
                    <Check size={15} />
                  </button>
                ) : (
                  <button
                    onClick={() => setStatus(w, 'learning')}
                    title="Back to learning"
                    className="rounded p-1.5 text-muted hover:bg-panel hover:text-amber-600"
                  >
                    <GraduationCap size={15} />
                  </button>
                )}
                <button
                  onClick={() => remove(w)}
                  title="Delete"
                  className="rounded p-1.5 text-muted hover:bg-panel hover:text-red-500"
                >
                  <Trash2 size={15} />
                </button>
              </div>
              {open === w.id && (
                <div className="mt-2 space-y-2 pl-5 text-sm">
                  {w.pos && <p className="italic text-muted">{w.pos}</p>}
                  {w.explanation && <p className="text-ink/85">{w.explanation}</p>}
                  {w.contexts.map((c) => (
                    <blockquote key={c.id} className="border-l-2 border-line pl-3 font-serif text-ink/90">
                      <Highlighted sentence={c.sentence} forms={[w.lemma, ...w.forms]} />
                      {c.book_title && (
                        <span className="ml-2 font-sans text-xs text-muted">— {c.book_title}</span>
                      )}
                    </blockquote>
                  ))}
                </div>
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
