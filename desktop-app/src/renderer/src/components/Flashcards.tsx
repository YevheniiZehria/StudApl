import { Layers, Loader2, PartyPopper, Volume2 } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { useSettings } from '@/hooks/useSettings'
import { useTTS } from '@/hooks/useTTS'
import { api } from '@/lib/api'
import type { Word } from '@/lib/types'
import ClozeCard, { clozeParts } from './ClozeCard'
import Highlighted from './Highlighted'

type Grade = 'again' | 'hard' | 'good' | 'known'

const GRADES: { id: Grade; label: string; key: string; cls: string }[] = [
  { id: 'again', label: 'Again', key: '1', cls: 'hover:border-red-400 hover:text-red-500' },
  { id: 'hard', label: 'Hard', key: '2', cls: 'hover:border-orange-400 hover:text-orange-500' },
  { id: 'good', label: 'Good', key: '3', cls: 'hover:border-sky-400 hover:text-sky-500' },
  { id: 'known', label: 'Known ✓', key: '4', cls: 'hover:border-emerald-500 hover:text-emerald-600' },
]

export default function Flashcards() {
  const { settings } = useSettings()
  const speak = useTTS(settings!.src_lang)
  const [queue, setQueue] = useState<Word[] | null>(null)
  const [revealed, setRevealed] = useState(false)
  const [done, setDone] = useState({ reviewed: 0, known: 0 })
  const [practice, setPractice] = useState(false)
  const [mode, setMode] = useState<'cards' | 'cloze'>(() =>
    localStorage.getItem('flashcards.mode') === 'cloze' ? 'cloze' : 'cards',
  )

  const switchMode = (m: 'cards' | 'cloze') => {
    localStorage.setItem('flashcards.mode', m)
    setMode(m)
    setRevealed(false)
  }

  const load = useCallback(async (all: boolean) => {
    setQueue(null)
    setPractice(all)
    setQueue(await api<Word[]>(`/review/due?limit=30${all ? '&all=true' : ''}`))
  }, [])

  useEffect(() => {
    load(false)
  }, [load])

  const card = queue?.[0]
  // Cloze needs the word inside its saved sentence; other cards fall back to the classic view.
  const cloze = mode === 'cloze' && !!card && clozeParts(card) !== null

  const grade = useCallback(
    async (g: Grade) => {
      if (!card) return
      await api(`/review/${card.id}`, { method: 'POST', json: { grade: g } })
      setDone((d) => ({ reviewed: d.reviewed + 1, known: d.known + (g === 'known' ? 1 : 0) }))
      setRevealed(false)
      // "again" puts the card back at the end of this session
      setQueue((q) => (q ? [...q.slice(1), ...(g === 'again' ? [q[0]] : [])] : q))
    },
    [card],
  )

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!card || cloze) return
      if (e.key === ' ' || e.key === 'Enter') {
        e.preventDefault()
        if (!revealed) setRevealed(true)
        else speak(card.lemma)
      } else if (revealed) {
        const g = GRADES.find((x) => x.key === e.key)
        if (g) grade(g.id)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [card, cloze, revealed, grade, speak])

  if (!queue) {
    return (
      <div className="flex h-full items-center justify-center text-muted">
        <Loader2 className="animate-spin" />
      </div>
    )
  }

  if (!card) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-4 text-center text-muted">
        {done.reviewed > 0 ? (
          <>
            <PartyPopper size={40} className="text-accent" />
            <p className="text-lg text-ink">Session complete!</p>
            <p>
              {done.reviewed} reviews · {done.known} words moved to Known
            </p>
          </>
        ) : (
          <>
            <Layers size={40} />
            <p className="text-lg text-ink">No cards due right now</p>
            <p>Words you look up while reading become flashcards.</p>
          </>
        )}
        {!practice && (
          <button
            onClick={() => load(true)}
            className="rounded-lg border border-line px-4 py-2 text-ink hover:bg-panel"
          >
            Practice all learning words anyway
          </button>
        )}
      </div>
    )
  }

  const ctx = card.contexts[0]
  const forms = [card.lemma, ...card.forms]

  return (
    <div className="flex h-full flex-col items-center justify-center px-8">
      <div className="mb-4 flex items-center gap-4 text-sm text-muted">
        <div className="flex rounded-full border border-line p-0.5 text-xs">
          {(['cards', 'cloze'] as const).map((m) => (
            <button
              key={m}
              onClick={() => switchMode(m)}
              className={`rounded-full px-3 py-1 ${mode === m ? 'bg-panel font-medium text-ink' : 'hover:text-ink'}`}
            >
              {m === 'cards' ? 'Cards' : 'Context Cloze'}
            </button>
          ))}
        </div>
        <span>
          {queue.length} left {practice && '· practice mode'}
        </span>
      </div>
      <div
        className="pop-in w-full max-w-2xl rounded-2xl border border-line bg-panel/60 p-8 shadow-lg"
        key={card.id}
      >
        {cloze ? (
          <ClozeCard card={card} onGrade={grade} onSpeak={speak} />
        ) : (
          <>
            <div className="flex items-center justify-center gap-2">
              <h2 className="text-3xl font-semibold">{card.lemma}</h2>
              <button
                onClick={() => speak(card.lemma)}
                className="rounded-full p-2 text-accent hover:bg-panel"
              >
                <Volume2 size={20} />
              </button>
            </div>
            {card.ipa && <p className="mt-1 text-center font-mono text-sm text-muted">/{card.ipa}/</p>}
            {ctx && (
              <blockquote className="mt-6 text-center font-serif text-lg leading-relaxed">
                “<Highlighted sentence={ctx.sentence} forms={forms} />”
                {ctx.book_title && (
                  <span className="mt-1 block font-sans text-xs text-muted">— {ctx.book_title}</span>
                )}
              </blockquote>
            )}

            {revealed ? (
              <div className="pop-in mt-6 border-t border-line pt-5 text-center">
                <p className="text-xl font-medium text-accent">{card.translation}</p>
                {card.pos && <p className="mt-1 text-sm italic text-muted">{card.pos}</p>}
                {card.explanation && (
                  <p className="mx-auto mt-3 max-w-lg text-sm leading-relaxed">{card.explanation}</p>
                )}
              </div>
            ) : (
              <div className="mt-6 flex justify-center">
                <button
                  onClick={() => setRevealed(true)}
                  className="rounded-lg bg-accent px-6 py-2.5 font-medium text-white hover:opacity-90"
                >
                  Show answer <span className="ml-1 text-xs opacity-75">Space</span>
                </button>
              </div>
            )}
          </>
        )}
      </div>

      {revealed && !cloze && (
        <div className="mt-6 flex gap-3">
          {GRADES.map((g) => (
            <button
              key={g.id}
              onClick={() => grade(g.id)}
              className={`rounded-lg border border-line bg-paper px-5 py-2.5 text-sm font-medium ${g.cls}`}
            >
              {g.label} <span className="ml-1 text-xs text-muted">{g.key}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
