import * as pdfjs from 'pdfjs-dist'
import type { TextItem } from 'pdfjs-dist/types/src/display/api'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import type { Chapter } from './types'

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl

const PAGES_PER_CHAPTER = 10

interface Line {
  text: string
  y: number
  h: number
}

function pageLines(items: TextItem[]): Line[] {
  const lines: Line[] = []
  let cur: Line | null = null
  for (const it of items) {
    const y = it.transform[5]
    const h = Math.abs(it.transform[3]) || it.height || 10
    if (cur && Math.abs(cur.y - y) > h * 0.5) {
      lines.push(cur)
      cur = null
    }
    if (!cur) cur = { text: '', y, h }
    cur.text += it.str
    if (it.hasEOL) {
      lines.push(cur)
      cur = null
    }
  }
  if (cur) lines.push(cur)
  return lines
    .map((l) => ({ ...l, text: l.text.replace(/\s+/g, ' ').trim() }))
    .filter((l) => l.text && !/^\d{1,4}$/.test(l.text)) // drop empty lines and page numbers
}

/** Join PDF lines into reflowable paragraphs (gap / short-line heuristics + de-hyphenation). */
function linesToParagraphs(lines: Line[]): string[] {
  if (!lines.length) return []
  const gaps = lines
    .slice(1)
    .map((l, i) => Math.abs(lines[i].y - l.y))
    .filter((g) => g > 0)
  const medianGap = gaps.sort((a, b) => a - b)[Math.floor(gaps.length / 2)] ?? 14
  const maxLen = Math.max(...lines.map((l) => l.text.length))

  const paras: string[] = []
  let buf = lines[0].text
  for (let i = 1; i < lines.length; i++) {
    const prev = lines[i - 1]
    const line = lines[i]
    const gap = Math.abs(prev.y - line.y)
    const shortEnd = prev.text.length < maxLen * 0.75 && /[.!?:"”’)]$/.test(prev.text)
    if (gap > medianGap * 1.45 || shortEnd) {
      paras.push(buf)
      buf = line.text
    } else if (/[A-Za-z]-$/.test(buf) && /^[a-z]/.test(line.text)) {
      buf = buf.slice(0, -1) + line.text
    } else {
      buf += ' ' + line.text
    }
  }
  paras.push(buf)
  return paras
}

export async function extractPdf(
  file: File,
  onProgress?: (done: number, total: number) => void,
): Promise<{ title: string; author: string; chapters: Chapter[] }> {
  const task = pdfjs.getDocument({ data: new Uint8Array(await file.arrayBuffer()) })
  const doc = await task.promise
  const meta = (await doc.getMetadata().catch(() => null))?.info as Record<string, string> | undefined
  const chapters: Chapter[] = []
  let chunk: string[] = []
  let chunkStart = 1
  let words = 0

  for (let p = 1; p <= doc.numPages; p++) {
    const page = await doc.getPage(p)
    const content = await page.getTextContent()
    const items = content.items.filter((i): i is TextItem => 'str' in i)
    const paras = linesToParagraphs(pageLines(items))
    words += paras.join(' ').split(/\s+/).length
    // Join a paragraph split across a page break (no sentence end, next starts lowercase).
    if (
      chunk.length &&
      paras.length &&
      !/[.!?:"”]$/.test(chunk[chunk.length - 1]) &&
      /^[a-z]/.test(paras[0])
    ) {
      chunk[chunk.length - 1] += ' ' + paras.shift()
    }
    chunk.push(...paras)
    if (p % PAGES_PER_CHAPTER === 0 || p === doc.numPages) {
      if (chunk.length) chapters.push({ title: `Pages ${chunkStart}–${p}`, paragraphs: chunk })
      chunk = []
      chunkStart = p + 1
    }
    page.cleanup()
    onProgress?.(p, doc.numPages)
  }
  await task.destroy()
  if (words < 20) throw new Error('This PDF has no selectable text (it is probably a scanned image).')
  return {
    title: meta?.Title?.trim() || file.name.replace(/\.pdf$/i, ''),
    author: meta?.Author?.trim() || '',
    chapters,
  }
}
