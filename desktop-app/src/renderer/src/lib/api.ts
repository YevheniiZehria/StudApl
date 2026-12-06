let infoPromise: Promise<{ url: string; token: string }> | null = null

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message)
  }
}

type Opts = Omit<RequestInit, 'body'> & { json?: unknown; body?: BodyInit }

/** Explain a failed connection: which URL, why, and what the engine process is doing. */
async function unreachable(url: string, err: unknown): Promise<ApiError> {
  const reason = err instanceof Error ? `${err.name}: ${err.message}` : String(err)
  let detail = ''
  try {
    const st = await window.desktop.backendStatus()
    if (!st.running) {
      detail = ` The engine process has stopped (exit code ${st.exitCode ?? 'unknown'}).`
      const last = st.tail
        .filter((l) => !l.startsWith('INFO:'))
        .slice(-3)
        .join(' | ')
      if (last) detail += ` Last output: ${last}`
    } else if (st.url && st.url !== url) {
      detail = ` The engine was restarted at ${st.url}; please retry.`
    }
  } catch {
    /* status unavailable */
  }
  return new ApiError(`Local engine is not reachable at ${url} (${reason}).${detail}`, 0)
}

export async function api<T>(path: string, opts: Opts = {}): Promise<T> {
  infoPromise ??= window.desktop.backendInfo()
  let { url, token } = await infoPromise
  const headers = new Headers(opts.headers)
  let body = opts.body
  if (opts.json !== undefined) {
    headers.set('content-type', 'application/json')
    body = JSON.stringify(opts.json)
  }
  let res: Response
  try {
    headers.set('x-app-token', token)
    res = await fetch(url + path, { ...opts, headers, body })
  } catch (e) {
    // The engine may have been restarted on a new port/token: re-read it and retry once.
    infoPromise = window.desktop.backendInfo()
    const fresh = await infoPromise.catch(() => null)
    if (!fresh || (fresh.url === url && fresh.token === token)) throw await unreachable(url, e)
    ;({ url, token } = fresh)
    headers.set('x-app-token', token)
    try {
      res = await fetch(url + path, { ...opts, headers, body })
    } catch (e2) {
      throw await unreachable(url, e2)
    }
  }
  if (!res.ok) {
    let msg = res.statusText
    try {
      const data = await res.json()
      msg = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
    } catch {
      /* not JSON */
    }
    throw new ApiError(msg, res.status)
  }
  return (res.status === 204 ? undefined : await res.json()) as T
}

/** Read a Server-Sent Events stream (fetch-based so the auth header can be sent). */
export async function apiStream<T>(path: string, onEvent: (data: T) => void, signal?: AbortSignal) {
  infoPromise ??= window.desktop.backendInfo()
  const { url, token } = await infoPromise
  const res = await fetch(url + path, { headers: { 'x-app-token': token }, signal })
  if (!res.ok || !res.body) throw new ApiError(res.statusText || 'Stream failed', res.status)
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  let buf = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) return
    buf += value
    let i: number
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const chunk = buf.slice(0, i)
      buf = buf.slice(i + 2)
      const data = chunk
        .split('\n')
        .filter((l) => l.startsWith('data:'))
        .map((l) => l.slice(5).trimStart())
        .join('\n')
      if (data) onEvent(JSON.parse(data) as T)
    }
  }
}

const blobUrls = new Map<string, Promise<string | null>>()

/** Object URL for an authenticated backend image (e.g. a book cover); null if missing. */
export function apiBlobUrl(path: string): Promise<string | null> {
  let p = blobUrls.get(path)
  if (!p) {
    p = (async () => {
      infoPromise ??= window.desktop.backendInfo()
      const { url, token } = await infoPromise
      const res = await fetch(url + path, { headers: { 'x-app-token': token } })
      return res.ok ? URL.createObjectURL(await res.blob()) : null
    })().catch(() => null)
    blobUrls.set(path, p)
  }
  return p
}
