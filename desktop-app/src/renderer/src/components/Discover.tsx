import { BookOpen, Check, Download, Loader2, Search, TriangleAlert } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, apiStream } from '@/lib/api'
import { langName } from '@/lib/languages'
import type { DiscoverResult, InstallJob, SearchPage } from '@/lib/types'

interface Props {
  onOpen: (bookId: number) => void
  onInstalled: () => void
}

const LANG_PILLS: [string, string][] = [
  ['', 'All'],
  ['en', 'English'],
  ['fr', 'French'],
  ['de', 'German'],
  ['es', 'Spanish'],
  ['ro', 'Romanian'],
  ['ru', 'Russian'],
  ['it', 'Italian'],
]
const TOPICS = [
  'Fiction',
  'Poetry',
  'Philosophy',
  'Adventure',
  'Children',
  'Science',
  'History',
  'Fairy tales',
]
const SOURCE_LABEL: Record<string, string> = {
  gutendex: 'Gutenberg',
  standardebooks: 'Standard Ebooks',
  feedbooks: 'Feedbooks',
  googlebooks: 'Google Books',
  wikisource: 'Wikisource',
  archiveorg: 'Archive.org',
  openlibrary: 'Open Library',
}
const SOURCE_CHIPS: [string, string][] = [['', 'All sources'], ...Object.entries(SOURCE_LABEL)]
const TERMINAL = ['installed', 'error']
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

const keyOf = (r: DiscoverResult) => `${r.source}:${r.external_id}`

// Module-level so results survive leaving and re-entering the tab (instant back-navigation).
const pageCache = new Map<string, SearchPage>()
const lastQuery = { q: '', lang: '', source: '' }

type InstallState = { job: InstallJob | null; error?: string }

function statusText(job: InstallJob | null): string {
  if (!job || job.status === 'queued') return 'Starting…'
  if (job.status === 'downloading')
    return job.total
      ? `Downloading ${Math.round(job.progress * 100)}%`
      : `Downloading ${(job.bytes / 1e6).toFixed(1)} MB`
  if (job.status === 'parsing') return 'Parsing chapters…'
  return job.status === 'installed' ? 'Installed' : 'Failed'
}

function Card({
  r,
  installedId,
  state,
  onInstall,
  onOpen,
}: {
  r: DiscoverResult
  installedId?: number
  state?: InstallState
  onInstall: () => void
  onOpen: (id: number) => void
}) {
  const [imgOk, setImgOk] = useState(true)
  const job = state?.job ?? null
  const running = !!state && !state.error && job?.status !== 'installed'
  const pct = job?.status === 'downloading' ? job.progress * 100 : job?.status === 'parsing' ? 100 : 5

  return (
    <div className="flex h-full flex-col">
      <div className="relative aspect-[2/3] overflow-hidden rounded-lg bg-panel shadow-md">
        {r.cover_url && imgOk ? (
          <img
            src={r.cover_url}
            alt=""
            loading="lazy"
            onError={() => setImgOk(false)}
            className="h-full w-full object-cover"
          />
        ) : (
          <div className="flex h-full flex-col justify-between bg-accent/80 p-4 text-white">
            <p className="line-clamp-5 font-serif text-lg font-semibold leading-snug">{r.title}</p>
            <BookOpen size={18} className="opacity-70" />
          </div>
        )}
        <span className="absolute right-2 top-2 z-10 max-w-[70%] truncate rounded bg-white/85 px-1.5 py-0.5 text-[10px] font-semibold text-neutral-800 shadow-sm">
          {SOURCE_LABEL[r.source] ?? r.source}
        </span>
        {r.language && (
          <span className="absolute left-2 top-2 z-10 rounded bg-black/55 px-1.5 py-0.5 text-[11px] font-medium uppercase text-white">
            {r.language}
          </span>
        )}
      </div>
      <p className="mt-2 line-clamp-2 min-h-[2.75rem] text-sm font-medium leading-snug" title={r.title}>
        {r.title}
      </p>
      <p className="truncate text-xs text-muted">{r.authors.join(', ') || 'Unknown author'}</p>
      <p className="truncate text-[11px] text-muted/80" title={r.summary}>
        {r.available_formats.join(', ')}
      </p>

      <div className="mt-auto pt-2">
        {installedId !== undefined ? (
          <button
            onClick={() => onOpen(installedId)}
            className="flex w-full items-center justify-center gap-1.5 rounded-md bg-panel px-3 py-1.5 text-sm font-medium text-ink hover:opacity-80"
          >
            <Check size={14} /> Open in Reader
          </button>
        ) : running ? (
          <div className="rounded-md bg-panel px-3 py-1.5">
            <div className="flex items-center gap-1.5 text-xs text-muted">
              <Loader2 size={12} className="animate-spin" />
              {statusText(job)}
            </div>
            <div className="mt-1 h-1 overflow-hidden rounded bg-line">
              <div className="h-full bg-accent transition-[width]" style={{ width: `${pct}%` }} />
            </div>
          </div>
        ) : (
          <>
            <button
              onClick={onInstall}
              className="flex w-full items-center justify-center gap-1.5 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white hover:opacity-90"
            >
              <Download size={14} /> {state?.error ? 'Retry install' : 'Install to Library'}
            </button>
            {state?.error && (
              <p className="mt-1 line-clamp-3 break-words text-[11px] text-red-600" title={state.error}>
                {state.error}
              </p>
            )}
          </>
        )}
      </div>
    </div>
  )
}

export default function Discover({ onOpen, onInstalled }: Props) {
  const [input, setInput] = useState(lastQuery.q)
  const [q, setQ] = useState(lastQuery.q)
  const [lang, setLang] = useState(lastQuery.lang)
  const [source, setSource] = useState(lastQuery.source)
  const [pages, setPages] = useState<SearchPage[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [installed, setInstalled] = useState<Record<string, number>>({})
  const [installs, setInstalls] = useState<Record<string, InstallState>>({})
  const reqId = useRef(0)

  // Debounce typing.
  useEffect(() => {
    const t = setTimeout(() => setQ(input.trim()), 400)
    return () => clearTimeout(t)
  }, [input])

  const loadPage = useCallback(
    async (page: number) => {
      const key = `${q.toLowerCase()}|${lang}|${source}|${page}`
      const id = ++reqId.current
      let data = pageCache.get(key)
      if (!data) {
        setLoading(true)
        setError(null)
        try {
          const params = new URLSearchParams({ q, lang, sources: source, page: String(page) })
          data = await api<SearchPage>(`/discover/search?${params}`)
          if (data.results.length || !data.errors.length) pageCache.set(key, data)
        } catch (e) {
          if (id === reqId.current) setError((e as Error).message)
          return
        } finally {
          if (id === reqId.current) setLoading(false)
        }
      }
      if (id !== reqId.current) return
      setPages((ps) => (page === 1 ? [data] : [...ps, data]))
      const ids = data.results.map(keyOf).join(',')
      if (ids) {
        api<Record<string, number>>(`/discover/installed?ids=${encodeURIComponent(ids)}`)
          .then((m) => setInstalled((cur) => ({ ...cur, ...m })))
          .catch(() => {})
      }
    },
    [q, lang, source],
  )

  useEffect(() => {
    lastQuery.q = q
    lastQuery.lang = lang
    lastQuery.source = source
    loadPage(1)
  }, [q, lang, source, loadPage])

  const install = async (r: DiscoverResult) => {
    const k = keyOf(r)
    setInstalls((s) => ({ ...s, [k]: { job: null } }))
    try {
      const { job_id } = await api<{ job_id: string }>('/discover/install', {
        method: 'POST',
        json: {
          source: r.source,
          external_id: r.external_id,
          title: r.title,
          authors: r.authors,
          language: r.language,
          cover_url: r.cover_url,
          download_url: r.download_url,
          downloads: r.downloads,
          preferred_format: r.available_formats[0] ?? '',
        },
      })
      let latest: InstallJob | null = null
      const onJob = (job: InstallJob) => {
        latest = job
        setInstalls((s) => ({ ...s, [k]: { job } }))
      }
      try {
        await apiStream<InstallJob>(`/discover/install/${job_id}/events`, onJob)
      } catch {
        /* stream dropped: fall back to polling below */
      }
      // The live stream can end early (e.g. connection dropped); the job keeps running on the
      // backend, so poll until it reaches a final state instead of reporting a vague failure.
      while (!latest || !TERMINAL.includes((latest as InstallJob).status)) {
        await sleep(1000)
        onJob(await api<InstallJob>(`/discover/install/${job_id}`))
      }
      const done = latest as InstallJob
      if (done.status === 'installed' && done.book_id !== null) {
        setInstalled((m) => ({ ...m, [k]: done.book_id! }))
        onInstalled()
      } else {
        const msg = done.error || 'Install failed (no details from the local engine)'
        setInstalls((s) => ({ ...s, [k]: { job: done, error: msg } }))
      }
    } catch (e) {
      setInstalls((s) => ({ ...s, [k]: { job: null, error: (e as Error).message } }))
    }
  }

  const results = pages.flatMap((p) => p.results)
  const last = pages[pages.length - 1]
  const failed = last?.errors ?? []
  const warnings = last?.warnings ?? []

  return (
    <div className="thin-scroll h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl px-8 py-8">
        <div className="mb-5">
          <h1 className="text-2xl font-semibold">Discover books</h1>
          <p className="mt-1 text-sm text-muted">
            Free public-domain books from Project Gutenberg, Standard Ebooks, Feedbooks, Google Books,
            Wikisource, Archive.org and Open Library.
          </p>
        </div>

        <div className="relative mb-3">
          <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Search by title, author or topic…"
            className="w-full rounded-lg border border-line bg-paper py-2.5 pl-9 pr-3 text-sm text-ink outline-none focus:border-accent"
          />
        </div>

        <div className="mb-2 flex flex-wrap gap-1.5">
          {LANG_PILLS.map(([code, label]) => (
            <button
              key={code || 'all'}
              onClick={() => setLang(code)}
              className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                lang === code ? 'bg-accent text-white' : 'bg-panel text-muted hover:text-ink'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="mb-2 flex flex-wrap gap-1.5">
          {SOURCE_CHIPS.map(([id, label]) => (
            <button
              key={id || 'all'}
              onClick={() => setSource(id)}
              className={`rounded-md px-2.5 py-0.5 text-xs font-medium transition-colors ${
                source === id ? 'bg-ink text-paper' : 'bg-panel text-muted hover:text-ink'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="mb-6 flex flex-wrap gap-1.5">
          {TOPICS.map((t) => (
            <button
              key={t}
              onClick={() => setInput(t)}
              className="rounded-md border border-line px-2.5 py-0.5 text-xs text-muted hover:border-accent hover:text-ink"
            >
              #{t.toLowerCase()}
            </button>
          ))}
        </div>

        {failed.length > 0 && (
          <div className="mb-4 flex items-center gap-2 rounded-lg bg-amber-500/10 px-3 py-2 text-sm text-amber-700">
            <TriangleAlert size={15} />
            Some sources are unreachable ({failed.map((f) => SOURCE_LABEL[f] ?? f).join(', ')}). Showing what
            we could find.
          </div>
        )}
        {warnings.map((w) => (
          <div
            key={w}
            className="mb-4 flex items-center gap-2 rounded-lg bg-amber-500/10 px-3 py-2 text-sm text-amber-700"
          >
            <TriangleAlert size={15} /> {w}
          </div>
        ))}
        {error && (
          <div className="mb-4 flex items-center gap-2 rounded-lg bg-red-500/10 px-3 py-2 text-sm text-red-600">
            <TriangleAlert size={15} /> {error}
            <button onClick={() => loadPage(1)} className="ml-auto underline">
              Retry
            </button>
          </div>
        )}

        {!loading && !error && pages.length > 0 && results.length === 0 && (
          <p className="py-16 text-center text-muted">
            No free books found{lang && ` in ${langName(lang)}`}. Try another search.
          </p>
        )}

        <div className="grid grid-cols-[repeat(auto-fill,minmax(160px,1fr))] gap-6">
          {results.map((r) => (
            <Card
              key={keyOf(r)}
              r={r}
              installedId={installed[keyOf(r)]}
              state={installs[keyOf(r)]}
              onInstall={() => install(r)}
              onOpen={onOpen}
            />
          ))}
        </div>

        <div className="flex justify-center py-8">
          {loading ? (
            <Loader2 className="animate-spin text-muted" />
          ) : (
            last?.has_more && (
              <button
                onClick={() => loadPage(last.page + 1)}
                className="rounded-lg bg-panel px-4 py-2 text-sm text-ink hover:opacity-80"
              >
                Load more
              </button>
            )
          )}
        </div>
      </div>
    </div>
  )
}
