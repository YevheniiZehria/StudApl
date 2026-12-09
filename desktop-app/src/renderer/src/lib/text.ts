export type Token = { w: true; t: string; o: number } | { w: false; t: string }

const WORD = /[\p{L}\p{M}]+(?:['’][\p{L}\p{M}]+)*(?:-[\p{L}\p{M}]+)*/gu

/** Split a paragraph into word tokens (with char offsets) and in-between text. */
export function tokenize(text: string): Token[] {
  const out: Token[] = []
  let last = 0
  for (const m of text.matchAll(WORD)) {
    const i = m.index
    if (i > last) out.push({ w: false, t: text.slice(last, i) })
    out.push({ w: true, t: m[0], o: i })
    last = i + m[0].length
  }
  if (last < text.length) out.push({ w: false, t: text.slice(last) })
  return out
}

/** Same normalization the backend uses for lookup keys / statuses. */
export function norm(word: string): string {
  return word.replace(/[’‘]/g, "'").toLowerCase()
}

const SENTENCE_END = /[.!?…]+["'”’»)\]]*(?=\s|$)/g

/** The sentence of `text` that contains the range [start, end). */
export function sentenceAround(text: string, start: number, end: number): string {
  let s = 0
  let e = text.length
  for (const m of text.matchAll(SENTENCE_END)) {
    const stop = m.index + m[0].length
    if (stop <= start) s = stop
    else if (m.index >= end) {
      e = stop
      break
    }
  }
  return text.slice(s, e).trim()
}

/** Wrap occurrences of any of `forms` in the sentence, for flashcards / vocab list. */
export function highlightParts(sentence: string, forms: string[]): { t: string; hit: boolean }[] {
  const escaped = [...forms]
    .filter(Boolean)
    .sort((a, b) => b.length - a.length)
    .map((f) => f.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/'/g, "['’]"))
  if (!escaped.length) return [{ t: sentence, hit: false }]
  const re = new RegExp(`(?<![\\p{L}])(${escaped.join('|')})(?![\\p{L}])`, 'giu')
  const parts: { t: string; hit: boolean }[] = []
  let last = 0
  for (const m of sentence.matchAll(re)) {
    if (m.index > last) parts.push({ t: sentence.slice(last, m.index), hit: false })
    parts.push({ t: m[0], hit: true })
    last = m.index + m[0].length
  }
  if (last < sentence.length) parts.push({ t: sentence.slice(last), hit: false })
  return parts
}

function editDistance(a: string, b: string): number {
  let prev = Array.from({ length: b.length + 1 }, (_, j) => j)
  for (let i = 1; i <= a.length; i++) {
    const cur = [i]
    for (let j = 1; j <= b.length; j++)
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1))
    prev = cur
  }
  return prev[b.length]
}

/** Typo-tolerant answer check: exact form/lemma, or 1 edit (2 for long words). */
export function answerMatches(answer: string, accepted: string[]): boolean {
  const a = norm(answer.trim())
  if (!a) return false
  return accepted.some((f) => {
    const t = norm(f)
    return a === t || editDistance(a, t) <= (t.length >= 8 ? 2 : t.length >= 4 ? 1 : 0)
  })
}
