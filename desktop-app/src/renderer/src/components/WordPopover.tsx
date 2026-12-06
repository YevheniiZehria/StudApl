import { autoUpdate, flip, offset, shift, useFloating } from '@floating-ui/react-dom'
import { Check, CloudOff, GraduationCap, Loader2, RotateCcw, Trash2, Volume2, X } from 'lucide-react'
import { useLayoutEffect } from 'react'
import type { LookupResult, Status } from '@/lib/types'

export interface PopoverState {
  id: number
  text: string
  sentence: string
  rect: DOMRect
  data: LookupResult | null
  loading: boolean
  error: string | null
}

interface Props {
  pop: PopoverState
  onClose: () => void
  onSpeak: (text: string) => void
  onStatus: (s: Status | null) => void
  onRetry: () => void
}

function Skeleton() {
  return (
    <div className="animate-pulse space-y-2 py-1">
      <div className="h-5 w-2/5 rounded bg-panel" />
      <div className="h-3 w-full rounded bg-panel" />
      <div className="h-3 w-4/5 rounded bg-panel" />
    </div>
  )
}

export default function WordPopover({ pop, onClose, onSpeak, onStatus, onRetry }: Props) {
  const { refs, floatingStyles } = useFloating({
    strategy: 'fixed',
    placement: 'bottom',
    middleware: [offset(10), flip({ padding: 12 }), shift({ padding: 12 })],
    whileElementsMounted: autoUpdate,
  })

  useLayoutEffect(() => {
    refs.setReference({ getBoundingClientRect: () => pop.rect })
  }, [pop.rect, refs])

  const d = pop.data
  const isPhrase = pop.text.trim().includes(' ')
  const status = d?.status ?? null

  return (
    <div
      ref={refs.setFloating}
      style={floatingStyles}
      className="pop-in z-40 w-[min(380px,calc(100vw-24px))] rounded-xl border border-line bg-paper p-4 font-sans text-ink shadow-2xl"
      onMouseUp={(e) => e.stopPropagation()}
    >
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <h3 className="truncate text-lg font-semibold" title={pop.text}>
              {pop.text}
            </h3>
            <button
              onClick={() => onSpeak(pop.text)}
              title="Pronounce (Space)"
              className="shrink-0 rounded-full p-1.5 text-accent hover:bg-panel"
            >
              <Volume2 size={17} />
            </button>
          </div>
          {d && (d.ipa || d.pos) && (
            <p className="mt-0.5 text-sm text-muted">
              {d.ipa && <span className="font-mono">/{d.ipa}/</span>}
              {d.ipa && d.pos && <span className="mx-1.5">·</span>}
              {d.pos && <span className="italic">{d.pos}</span>}
              {d.lemma && d.lemma.toLowerCase() !== pop.text.toLowerCase() && (
                <span className="ml-1.5">
                  (from <b className="font-medium text-ink">{d.lemma}</b>)
                </span>
              )}
            </p>
          )}
        </div>
        <button
          onClick={onClose}
          title="Close (Esc)"
          className="rounded p-1 text-muted hover:bg-panel hover:text-ink"
        >
          <X size={16} />
        </button>
      </div>

      <div className="mt-3 border-t border-line pt-3">
        {!d && pop.loading && <Skeleton />}
        {!d && pop.error && (
          <div className="space-y-2">
            <p className="text-sm text-red-500">{pop.error}</p>
            <button
              onClick={onRetry}
              className="flex items-center gap-1.5 text-sm text-accent hover:underline"
            >
              <RotateCcw size={13} /> Try again
            </button>
          </div>
        )}
        {d && (
          <>
            <p className="text-[17px] font-medium leading-snug text-accent">{d.translation}</p>
            {d.explanation && <p className="mt-2 text-sm leading-relaxed text-ink/85">{d.explanation}</p>}
            {pop.loading && (
              <p className="mt-2 flex items-center gap-1.5 text-xs text-muted">
                <Loader2 size={12} className="animate-spin" /> Refining for this sentence…
              </p>
            )}
            {!pop.loading && d.source === 'cache-generic' && (
              <p className="mt-2 flex items-center gap-1.5 text-xs text-muted">
                <CloudOff size={12} /> Offline: explanation from an earlier sentence.
                {pop.error && (
                  <button onClick={onRetry} className="text-accent hover:underline">
                    Retry
                  </button>
                )}
              </p>
            )}
          </>
        )}
      </div>

      {d?.word_id && (
        <div className="mt-3 flex items-center gap-1.5 border-t border-line pt-3 text-xs">
          <button
            onClick={() => onStatus('learning')}
            className={`flex items-center gap-1 rounded-md px-2.5 py-1.5 ${
              status === 'learning' ? 'bg-amber-400/25 font-medium text-ink' : 'text-muted hover:bg-panel'
            }`}
          >
            <GraduationCap size={14} /> Learning
          </button>
          <button
            onClick={() => onStatus('known')}
            className={`flex items-center gap-1 rounded-md px-2.5 py-1.5 ${
              status === 'known' ? 'bg-emerald-500/20 font-medium text-ink' : 'text-muted hover:bg-panel'
            }`}
          >
            <Check size={14} /> Known
          </button>
          <div className="flex-1" />
          {status && (
            <button
              onClick={() => onStatus(null)}
              title={isPhrase ? 'Remove from vocabulary' : 'Remove from vocabulary (mark as new)'}
              className="rounded-md p-1.5 text-muted hover:bg-panel hover:text-red-500"
            >
              <Trash2 size={14} />
            </button>
          )}
        </div>
      )}
    </div>
  )
}
