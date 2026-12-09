import { ArrowLeft, ChevronLeft, ChevronRight, Highlighter, List, Loader2 } from 'lucide-react'
import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { FONTS, useSettings } from '@/hooks/useSettings'
import { useTTS } from '@/hooks/useTTS'
import { api } from '@/lib/api'
import { norm, sentenceAround, tokenize } from '@/lib/text'
import type { Block, BookFull, ChapterContent, LookupResult, Status } from '@/lib/types'
import WordPopover, { type PopoverState } from './WordPopover'

// Common long words not worth pre-fetching.
const PREFETCH_SKIP = new Set([
  'because',
  'through',
  'without',
  'between',
  'another',
  'himself',
  'herself',
  'nothing',
  'something',
  'everything',
  'someone',
  'however',
  'already',
  'against',
  'anything',
  'everyone',
])
const PREFETCH_MAX = 6

interface Props {
  bookId: number
  onTitle: (t: string) => void
  onClose: () => void
}

const GAP = 72
const MAX_PHRASE_WORDS = 15

/** Word spans for `text`, with offsets relative to the whole block (`base`). */
function words(text: string, base: number, keyPrefix: string) {
  return tokenize(text).map((t, j) =>
    t.w ? (
      <span key={`${keyPrefix}${j}`} className="w" data-w={norm(t.t)} data-o={t.o + base}>
        {t.t}
      </span>
    ) : (
      t.t
    ),
  )
}

/** Block text split into plain / emphasized segments, each tokenized into word spans. */
function inline(b: Block) {
  if (!b.em?.length) return words(b.text, 0, '')
  const out: React.ReactNode[] = []
  let last = 0
  const ranges = [...b.em].sort((x, y) => x[0] - y[0])
  ranges.forEach(([s, e, k], i) => {
    if (s < last) return // overlapping range: skip
    if (s > last) out.push(...words(b.text.slice(last, s), last, `t${i}-`))
    const Tag = k === 'b' ? 'strong' : 'em'
    out.push(<Tag key={`e${i}`}>{words(b.text.slice(s, e), s, `e${i}-`)}</Tag>)
    last = e
  })
  if (last < b.text.length) out.push(...words(b.text.slice(last), last, 'z-'))
  return out
}

/** Blocks rendered once per chapter; status classes are applied imperatively for speed. */
const ChapterView = memo(function ChapterView({ blocks }: { blocks: Block[] }) {
  return (
    <>
      {blocks.map((b, i) => {
        if (b.type === 'h') {
          const H = (b.level ?? 2) <= 2 ? 'h2' : 'h3'
          return (
            <H key={i} data-p={i} className="h">
              {inline(b)}
            </H>
          )
        }
        if (b.type === 'quote') {
          return (
            <blockquote key={i} data-p={i}>
              {inline(b)}
            </blockquote>
          )
        }
        return (
          <p key={i} data-p={i}>
            {inline(b)}
          </p>
        )
      })}
    </>
  )
})

export default function Reader({ bookId, onTitle, onClose }: Props) {
  const { settings } = useSettings()
  const [book, setBook] = useState<BookFull | null>(null)
  const speak = useTTS(book?.language || settings!.src_lang)
  const [content, setContent] = useState<ChapterContent | null>(null)
  const chapterCache = useRef(new Map<number, Promise<ChapterContent>>())
  const [error, setError] = useState<string | null>(null)
  const [chapter, setChapter] = useState(0)
  const [page, setPage] = useState(0)
  const [pages, setPages] = useState(1)
  const [size, setSize] = useState({ w: 0, h: 0 })
  const [showToc, setShowToc] = useState(false)
  const [pop, setPop] = useState<PopoverState | null>(null)

  const frameRef = useRef<HTMLDivElement>(null)
  const contentRef = useRef<HTMLDivElement>(null)
  const statuses = useRef(new Map<string, string>())
  const pending = useRef<{ fraction?: number; last?: boolean } | null>(null)
  const pos = useRef({ page: 0, pages: 1 })
  const reqId = useRef(0)
  const activeSpan = useRef<HTMLElement | null>(null)
  const wheel = useRef({ acc: 0, at: 0 })
  const session = useRef(new Map<string, LookupResult>())
  const prefetched = useRef(new Set<string>())
  const [highlights, setHighlights] = useState(() => localStorage.getItem('reader.highlights') !== 'off')

  const toggleHighlights = () =>
    setHighlights((h) => {
      localStorage.setItem('reader.highlights', h ? 'off' : 'on')
      return !h
    })

  // Load a local model into VRAM before the first click (no-op for cloud providers).
  useEffect(() => {
    api('/ai/warmup', { method: 'POST' }).catch(() => {})
  }, [])

  // ---------- load ----------
  useEffect(() => {
    api<BookFull>(`/books/${bookId}`)
      .then(async (b) => {
        const q = `?detail=true${b.language ? `&lang=${encodeURIComponent(b.language)}` : ''}`
        const st = await api<Record<string, string>>(`/vocab/statuses${q}`)
        statuses.current = new Map(Object.entries(st))
        setBook(b)
        onTitle(b.author ? `${b.title} — ${b.author}` : b.title)
        setChapter(Math.max(0, Math.min(b.progress_chapter, b.toc.length - 1)))
        pending.current = { fraction: b.progress_fraction }
      })
      .catch((e) => setError(e.message))
  }, [bookId, onTitle])

  // Chapters are fetched on demand (cached) and the next one is prefetched.
  const fetchChapter = useCallback(
    (i: number) => {
      let p = chapterCache.current.get(i)
      if (!p) {
        p = api<ChapterContent>(`/books/${bookId}/chapters/${i}`)
        p.catch(() => chapterCache.current.delete(i))
        chapterCache.current.set(i, p)
      }
      return p
    },
    [bookId],
  )

  useEffect(() => {
    if (!book) return
    let live = true
    fetchChapter(chapter)
      .then((c) => {
        if (!live) return
        setContent(c)
        if (chapter + 1 < book.toc.length) fetchChapter(chapter + 1).catch(() => {})
      })
      .catch((e) => live && setError(e.message))
    return () => {
      live = false
    }
  }, [book, chapter, fetchChapter])

  // ---------- layout ----------
  useLayoutEffect(() => {
    const el = frameRef.current
    if (!el) return
    const ro = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect
      setSize({ w: Math.floor(width), h: Math.floor(height) })
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [book])

  const fontSize = Number(settings!.font_size)
  const lineHeight = Number(settings!.line_height)
  const fontCss = FONTS[settings!.font_family]?.css ?? FONTS.serif.css
  const maxCol = Math.round(fontSize * 36)
  const cols =
    settings!.layout === 'single'
      ? 1
      : settings!.layout === 'spread'
        ? 2
        : size.w >= maxCol * 2 + GAP - fontSize * 6
          ? 2
          : 1
  const colW = Math.max(200, Math.min(maxCol, Math.floor((size.w - GAP * (cols - 1)) / cols)))
  const innerW = colW * cols + GAP * (cols - 1)
  const stride = innerW + GAP

  const closePopover = useCallback(() => {
    reqId.current++
    setPop(null)
    activeSpan.current?.classList.remove('active')
    activeSpan.current = null
  }, [])

  // Measure pages after the chapter or typography changes, keeping the reading position.
  useLayoutEffect(() => {
    const el = contentRef.current
    if (!el || !book || !content || content.index !== chapter || !size.w) return
    const total = Math.max(1, Math.ceil((el.scrollWidth - 1) / stride))
    const prev = pos.current
    let next: number
    if (pending.current?.last) next = total - 1
    else if (pending.current?.fraction !== undefined)
      next = Math.round(pending.current.fraction * (total - 1))
    else next = prev.pages > 1 ? Math.round((prev.page / (prev.pages - 1)) * (total - 1)) : 0
    pending.current = null
    next = Math.min(Math.max(0, next), total - 1)
    pos.current = { page: next, pages: total }
    setPages(total)
    setPage(next)
  }, [book, content, chapter, stride, colW, size.w, size.h, fontSize, lineHeight, fontCss])

  useEffect(() => {
    pos.current.page = page
  }, [page])

  // Apply familiarity classes to the rendered chapter.
  useLayoutEffect(() => {
    const el = contentRef.current
    if (!el) return
    el.querySelectorAll<HTMLElement>('span.w').forEach((s) => {
      const st = statuses.current.get(s.dataset.w!)
      s.classList.toggle('new', st === 'new')
      s.classList.toggle('learning', st === 'learning')
    })
  }, [content])

  /** status: 'new' (saved, never reviewed) | 'learning' | 'known' | null (removed). */
  const applyStatus = useCallback((forms: string[], status: string | null) => {
    const el = contentRef.current
    for (const f of forms) {
      if (status) statuses.current.set(f, status)
      else statuses.current.delete(f)
      el?.querySelectorAll<HTMLElement>(`span.w[data-w="${CSS.escape(f)}"]`).forEach((s) => {
        s.classList.toggle('new', status === 'new')
        s.classList.toggle('learning', status === 'learning')
      })
    }
  }, [])

  // Persist progress (debounced).
  useEffect(() => {
    if (!book || content?.index !== chapter) return
    const t = setTimeout(() => {
      const fraction = pages > 1 ? page / (pages - 1) : 0
      api(`/books/${book.id}/progress`, { method: 'PATCH', json: { chapter, fraction } }).catch(() => {})
    }, 600)
    return () => clearTimeout(t)
  }, [book, content, chapter, page, pages])

  // ---------- navigation ----------
  const goTo = useCallback(
    (c: number, opts: { fraction?: number; last?: boolean }) => {
      if (!book || c < 0 || c >= book.toc.length) return
      closePopover()
      pending.current = opts
      if (c === chapter) {
        // same chapter: re-run positioning directly
        const total = pos.current.pages
        setPage(opts.last ? total - 1 : Math.round((opts.fraction ?? 0) * (total - 1)))
        pending.current = null
      } else setChapter(c)
    },
    [book, chapter, closePopover],
  )

  const next = useCallback(() => {
    if (page < pages - 1) {
      closePopover()
      setPage(page + 1)
    } else goTo(chapter + 1, { fraction: 0 })
  }, [page, pages, chapter, goTo, closePopover])

  const prev = useCallback(() => {
    if (page > 0) {
      closePopover()
      setPage(page - 1)
    } else goTo(chapter - 1, { last: true })
  }, [page, chapter, goTo, closePopover])

  // ---------- lookup ----------
  const lookup = useCallback(
    (text: string, sentence: string, rect: DOMRect) => {
      const id = ++reqId.current
      const key = `${text}|${sentence}`
      const hit = session.current.get(key)
      if (hit) {
        setPop({ id, text, sentence, rect, data: hit, loading: false, error: null })
        return
      }
      setPop({ id, text, sentence, rect, data: null, loading: true, error: null })
      const params = new URLSearchParams({ text, sentence, book_id: String(bookId) })
      api<LookupResult>(`/lookup/cached?${params}`)
        .then((r) => setPop((p) => (p?.id === id && !p.data ? { ...p, data: r } : p)))
        .catch(() => {})
      api<LookupResult>('/lookup', { method: 'POST', json: { text, sentence, book_id: bookId } })
        .then((r) => {
          setPop((p) => (p?.id === id ? { ...p, data: r, loading: false, error: null } : p))
          if (r.source !== 'cache-generic') session.current.set(key, r)
          if (r.status && !text.includes(' ')) {
            // A fresh lookup of an unreviewed word stays "new" until it is reviewed or set.
            const prev = r.forms.map((f) => statuses.current.get(f)).find(Boolean)
            applyStatus(r.forms, r.status === 'learning' && prev !== 'learning' ? 'new' : r.status)
          }
        })
        .catch((e: Error) => setPop((p) => (p?.id === id ? { ...p, loading: false, error: e.message } : p)))
    },
    [bookId, applyStatus],
  )

  const lookupSpan = useCallback(
    (span: HTMLElement) => {
      const p = span.closest<HTMLElement>('[data-p]')
      if (!p || !content) return
      const para = content.blocks[Number(p.dataset.p)].text
      const start = Number(span.dataset.o)
      const text = span.textContent ?? ''
      activeSpan.current?.classList.remove('active')
      span.classList.add('active')
      activeSpan.current = span
      lookup(text, sentenceAround(para, start, start + text.length), span.getBoundingClientRect())
    },
    [content, lookup],
  )

  const onMouseUp = (e: React.MouseEvent) => {
    if (e.button !== 0 || !content) return
    const sel = window.getSelection()
    if (sel && !sel.isCollapsed && sel.toString().trim()) {
      const range = sel.getRangeAt(0)
      const node = range.startContainer
      const startEl = node.nodeType === Node.TEXT_NODE ? node.parentElement : (node as Element)
      const p = startEl?.closest<HTMLElement>('[data-p]')
      if (!p) return
      const spans = [...p.querySelectorAll<HTMLElement>('span.w')].filter((s) => range.intersectsNode(s))
      if (!spans.length) return
      if (spans.length === 1) {
        sel.removeAllRanges()
        lookupSpan(spans[0])
        return
      }
      const para = content.blocks[Number(p.dataset.p)].text
      const first = spans[0]
      const last = spans[Math.min(spans.length, MAX_PHRASE_WORDS) - 1]
      const start = Number(first.dataset.o)
      const end = Number(last.dataset.o) + (last.textContent?.length ?? 0)
      activeSpan.current?.classList.remove('active')
      activeSpan.current = null
      lookup(para.slice(start, end), sentenceAround(para, start, end), range.getBoundingClientRect())
      return
    }
    const span = (e.target as HTMLElement).closest<HTMLElement>('span.w')
    if (span) lookupSpan(span)
    else closePopover()
  }

  const setStatus = async (status: Status | null) => {
    const d = pop?.data
    if (!d?.word_id) return
    const forms = d.text.includes(' ') ? [] : d.forms
    if (status) await api(`/vocab/${d.word_id}`, { method: 'PATCH', json: { status } })
    else await api(`/vocab/${d.word_id}`, { method: 'DELETE' })
    applyStatus(forms, status)
    session.current.delete(`${pop!.text}|${pop!.sentence}`)
    setPop((p) =>
      p?.data ? { ...p, data: { ...p.data, status, word_id: status ? p.data.word_id : null } } : p,
    )
  }

  // ---------- background pre-fetch (local models only) ----------
  // Warms the lookup cache for a few long, unsaved words on the visible page, one at a time.
  // Any open popover (i.e. a manual click) aborts the queue so user lookups go first.
  const popOpen = pop !== null
  const ready0 = content?.index === chapter
  useEffect(() => {
    if (settings!.provider !== 'ollama' || !ready0 || popOpen || !content) return
    const ctl = new AbortController()
    const t = setTimeout(async () => {
      const view = contentRef.current?.parentElement?.getBoundingClientRect()
      const el = contentRef.current
      if (!view || !el) return
      const jobs: { text: string; sentence: string }[] = []
      const seen = new Set<string>()
      for (const span of el.querySelectorAll<HTMLElement>('span.w')) {
        const r = span.getBoundingClientRect()
        if (r.left < view.left || r.right > view.right) continue
        const w = span.dataset.w!
        if (w.length < 7 || seen.has(w) || statuses.current.has(w) || PREFETCH_SKIP.has(w)) continue
        const p = span.closest<HTMLElement>('[data-p]')
        if (!p) continue
        seen.add(w)
        const para = content.blocks[Number(p.dataset.p)].text
        const start = Number(span.dataset.o)
        const text = span.textContent ?? ''
        jobs.push({ text, sentence: sentenceAround(para, start, start + text.length) })
        if (jobs.length >= PREFETCH_MAX) break
      }
      for (const j of jobs) {
        const key = `${j.text}|${j.sentence}`
        if (ctl.signal.aborted) return
        if (prefetched.current.has(key)) continue
        prefetched.current.add(key)
        await api('/lookup/prefetch', {
          method: 'POST',
          json: { ...j, book_id: bookId },
          signal: ctl.signal,
        }).catch(() => prefetched.current.delete(key))
      }
    }, 800)
    return () => {
      clearTimeout(t)
      ctl.abort()
    }
  }, [settings, ready0, popOpen, content, page, bookId])

  // ---------- keyboard / wheel ----------
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest('input, textarea, select')) return
      if (e.key === 'ArrowRight' || e.key === 'PageDown') {
        e.preventDefault()
        next()
      } else if (e.key === 'ArrowLeft' || e.key === 'PageUp') {
        e.preventDefault()
        prev()
      } else if (e.key === 'Escape') {
        if (pop) closePopover()
        else setShowToc(false)
      } else if (e.key === ' ') {
        e.preventDefault()
        const selected = window.getSelection()?.toString().trim()
        if (pop) speak(pop.text)
        else if (selected) speak(selected)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [next, prev, pop, closePopover, speak])

  const onWheel = (e: React.WheelEvent) => {
    const w = wheel.current
    const now = Date.now()
    if (now - w.at < 350) return
    w.acc += e.deltaY || e.deltaX
    if (Math.abs(w.acc) > 60) {
      if (w.acc > 0) next()
      else prev()
      w.acc = 0
      w.at = now
    }
  }

  const overall = useMemo(() => {
    if (!book) return 0
    return ((chapter + (pages > 1 ? page / (pages - 1) : 1)) / Math.max(1, book.toc.length)) * 100
  }, [book, chapter, page, pages])

  if (error) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 text-muted">
        <p>{error}</p>
        <button onClick={onClose} className="text-accent hover:underline">
          Back to library
        </button>
      </div>
    )
  }
  if (!book) {
    return (
      <div className="flex h-full items-center justify-center text-muted">
        <Loader2 className="animate-spin" />
      </div>
    )
  }

  const ch = book.toc[chapter] ?? { index: 0, title: '' }
  const ready = content?.index === chapter
  const margin = Number(settings!.margin)

  return (
    <div className="relative flex h-full flex-col">
      {/* toolbar */}
      <div className="flex h-10 shrink-0 items-center gap-2 px-3 text-sm text-muted">
        <button onClick={onClose} className="rounded-md p-1.5 hover:bg-panel hover:text-ink" title="Library">
          <ArrowLeft size={16} />
        </button>
        <button
          onClick={() => setShowToc((s) => !s)}
          className="flex min-w-0 items-center gap-1.5 rounded-md px-2 py-1 hover:bg-panel hover:text-ink"
          title="Contents"
        >
          <List size={16} />
          <span className="truncate">{ch.title}</span>
        </button>
        <div className="flex-1" />
        <button
          onClick={toggleHighlights}
          title="Underline saved words (amber: new, blue: learning)"
          className={`flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs hover:bg-panel hover:text-ink ${
            highlights ? 'bg-panel text-ink' : ''
          }`}
        >
          <Highlighter size={13} /> Highlights: {highlights ? 'On' : 'Off'}
        </button>
      </div>

      {showToc && (
        <div className="thin-scroll pop-in absolute left-3 top-10 z-30 max-h-[70%] w-80 overflow-y-auto rounded-xl border border-line bg-paper p-1.5 shadow-2xl">
          {book.toc.map((c, i) => (
            <button
              key={i}
              onClick={() => {
                setShowToc(false)
                goTo(i, { fraction: 0 })
              }}
              className={`block w-full truncate rounded-md px-3 py-1.5 text-left text-sm ${
                i === chapter ? 'bg-panel font-medium text-ink' : 'text-muted hover:bg-panel hover:text-ink'
              }`}
            >
              {c.title}
            </button>
          ))}
        </div>
      )}

      {/* page */}
      <div
        className="relative min-h-0 flex-1"
        style={{ padding: `12px ${margin}px 20px` }}
        onWheel={onWheel}
        onMouseDown={() => setShowToc(false)}
      >
        {!ready && (
          <div className="absolute inset-0 flex items-center justify-center text-muted">
            <Loader2 className="animate-spin" />
          </div>
        )}
        <div ref={frameRef} className="h-full w-full">
          <div className="mx-auto h-full overflow-hidden" style={{ width: innerW }}>
            <div
              ref={contentRef}
              className={`book h-full ${highlights ? '' : 'no-hl'}`}
              onMouseUp={onMouseUp}
              style={{
                width: innerW,
                columnWidth: colW,
                columnGap: GAP,
                columnFill: 'auto',
                fontFamily: fontCss,
                fontSize,
                lineHeight,
                transform: `translateX(${-page * stride}px)`,
              }}
            >
              {ready && content && <ChapterView key={chapter} blocks={content.blocks} />}
            </div>
          </div>
        </div>

        <button
          onClick={prev}
          className="absolute inset-y-0 left-0 flex items-center px-2 text-muted opacity-0 transition-opacity hover:opacity-70"
          style={{ width: margin }}
          title="Previous page (←)"
        >
          <ChevronLeft size={28} />
        </button>
        <button
          onClick={next}
          className="absolute inset-y-0 right-0 flex items-center justify-end px-2 text-muted opacity-0 transition-opacity hover:opacity-70"
          style={{ width: margin }}
          title="Next page (→)"
        >
          <ChevronRight size={28} />
        </button>
      </div>

      {/* footer */}
      <div className="shrink-0 px-6 pb-2.5">
        <div className="h-0.5 overflow-hidden rounded bg-panel">
          <div className="h-full bg-accent/70 transition-[width]" style={{ width: `${overall}%` }} />
        </div>
        <div className="mt-1.5 flex justify-between text-xs text-muted">
          <span>
            Chapter {chapter + 1} / {book.toc.length}
          </span>
          <span>
            Page {page + 1} / {pages} · {Math.round(overall)}%
          </span>
        </div>
      </div>

      {pop && (
        <WordPopover
          pop={pop}
          onClose={closePopover}
          onSpeak={speak}
          onStatus={setStatus}
          onRetry={() => lookup(pop.text, pop.sentence, pop.rect)}
          bookId={bookId}
        />
      )}
    </div>
  )
}
