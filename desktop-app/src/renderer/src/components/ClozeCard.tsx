import { Check, Lightbulb, Volume2, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { answerMatches, highlightParts } from '@/lib/text'
import type { Word } from '@/lib/types'

type Grade = 'again' | 'hard' | 'good'

/** The parts of the card's saved book sentence with the target word, or null if not found. */
export function clozeParts(card: Word) {
  const ctx = card.contexts[0]
  if (!ctx || card.is_phrase) return null
  const parts = highlightParts(ctx.sentence, [card.lemma, ...card.forms])
  return parts.some((p) => p.hit) ? parts : null
}

interface Props {
  card: Word
  onGrade: (g: Grade) => void
  onSpeak: (text: string) => void
}

/** Fill-in-the-blank review inside the exact sentence where the word was met. */
export default function ClozeCard({ card, onGrade, onSpeak }: Props) {
  const parts = clozeParts(card)!
  const target = parts.find((p) => p.hit)!.t
  const [answer, setAnswer] = useState('')
  const [hint, setHint] = useState(false)
  const [result, setResult] = useState<boolean | null>(null)
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => input.current?.focus(), [])

  const check = () => {
    if (result !== null) {
      onGrade(!result ? 'again' : hint ? 'hard' : 'good')
      return
    }
    if (!answer.trim()) return
    const ok = answerMatches(answer, [target, card.lemma, ...card.forms])
    setResult(ok)
    onSpeak(target)
  }

  const ctx = card.contexts[0]
  return (
    <>
      <p className="text-center text-sm text-muted">Fill in the missing word</p>
      <blockquote className="mt-4 text-center font-serif text-xl leading-relaxed">
        “
        {parts.map((p, i) =>
          p.hit ? (
            <span
              key={i}
              className={`mx-0.5 rounded px-1 font-semibold ${
                result === null ? 'text-muted' : result ? 'bg-emerald-500/20' : 'bg-red-500/15'
              }`}
            >
              {result === null ? '______' : p.t}
            </span>
          ) : (
            <span key={i}>{p.t}</span>
          ),
        )}
        ”
        {ctx.book_title && (
          <span className="mt-1 block font-sans text-xs text-muted">— {ctx.book_title}</span>
        )}
      </blockquote>

      {hint && result === null && (
        <p className="pop-in mt-4 text-center text-sm">
          Starts with <b className="font-mono">{target[0]}…</b> · means{' '}
          <span className="font-medium text-accent">{card.translation}</span>
        </p>
      )}

      <form
        className="mt-6 flex justify-center gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          check()
        }}
      >
        <input
          ref={input}
          value={answer}
          onChange={(e) => setAnswer(e.target.value)}
          disabled={result !== null}
          placeholder="Type the word…"
          className="w-56 rounded-lg border border-line bg-paper px-3 py-2 text-center outline-none focus:border-accent"
          autoComplete="off"
          spellCheck={false}
        />
        {result === null && !hint && (
          <button
            type="button"
            onClick={() => setHint(true)}
            className="flex items-center gap-1 rounded-lg border border-line px-3 text-sm text-muted hover:bg-panel hover:text-ink"
          >
            <Lightbulb size={14} /> Hint
          </button>
        )}
        <button
          type="submit"
          autoFocus={result !== null}
          className="rounded-lg bg-accent px-5 py-2 font-medium text-white hover:opacity-90"
        >
          {result === null ? 'Check' : 'Next'} <span className="ml-1 text-xs opacity-75">Enter</span>
        </button>
      </form>

      {result !== null && (
        <div className="pop-in mt-5 border-t border-line pt-4 text-center">
          <p
            className={`flex items-center justify-center gap-1.5 ${result ? 'text-emerald-600' : 'text-red-500'}`}
          >
            {result ? <Check size={16} /> : <X size={16} />}
            {result ? (hint ? 'Correct (with hint)' : 'Correct!') : `It was “${target}”`}
            <button onClick={() => onSpeak(target)} className="rounded-full p-1 text-accent hover:bg-panel">
              <Volume2 size={15} />
            </button>
          </p>
          <p className="mt-2 text-lg font-medium text-accent">
            {card.lemma} — {card.translation}
          </p>
          {card.explanation && (
            <p className="mx-auto mt-2 max-w-lg text-sm leading-relaxed">{card.explanation}</p>
          )}
        </div>
      )}
    </>
  )
}
