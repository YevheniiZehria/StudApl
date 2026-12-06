import { api, ApiError } from './api'
import type { Book, BookPreview } from './types'

export const ACCEPTED = [
  '.epub',
  '.pdf',
  '.docx',
  '.fb2',
  '.txt',
  '.md',
  '.markdown',
  '.html',
  '.htm',
  '.rtf',
]

export function isSupported(name: string): boolean {
  return ACCEPTED.some((ext) => name.toLowerCase().endsWith(ext))
}

export type Preview = { kind: 'preview'; data: BookPreview } | { kind: 'book'; data: Book }

/**
 * Parse a file on the backend and return detected metadata for the import modal.
 * PDFs fall back to in-browser extraction (pdf.js) when the backend lacks PyMuPDF.
 */
export async function previewBook(file: File, onProgress?: (msg: string) => void): Promise<Preview> {
  if (!isSupported(file.name)) throw new Error(`Unsupported file: ${file.name}`)
  onProgress?.('Reading…')
  const form = new FormData()
  form.append('file', file, file.name)
  try {
    return { kind: 'preview', data: await api<BookPreview>('/books/preview', { method: 'POST', body: form }) }
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 415 && file.name.toLowerCase().endsWith('.pdf'))) throw e
  }
  const { extractPdf } = await import('./pdf') // keep pdf.js out of the startup bundle
  const book = await extractPdf(file, (d, t) => onProgress?.(`Extracting text… page ${d}/${t}`))
  onProgress?.('Saving…')
  const saved = await api<Book>('/books/text', { method: 'POST', json: { ...book, format: 'pdf' } })
  return { kind: 'book', data: saved }
}

export interface ConfirmMeta {
  title: string
  author: string
  language: string
  target_language: string
}

export function confirmImport(uploadId: string, meta: ConfirmMeta): Promise<Book> {
  return api<Book>('/books/confirm', { method: 'POST', json: { upload_id: uploadId, ...meta } })
}
