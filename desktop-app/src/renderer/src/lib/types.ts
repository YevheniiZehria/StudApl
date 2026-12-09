export type Status = 'learning' | 'known'

export interface Chapter {
  title: string
  paragraphs: string[]
}

export interface Block {
  type: 'h' | 'p' | 'quote'
  text: string
  level?: number
  /** [start, end, 'i' | 'b'] character ranges into `text` */
  em?: [number, number, 'i' | 'b'][]
}

export interface ChapterContent {
  index: number
  title: string
  blocks: Block[]
}

export interface TocEntry {
  index: number
  title: string
}

export interface Book {
  id: number
  title: string
  author: string
  format: string
  language: string
  target_language: string
  source: string
  external_id: string
  has_cover: boolean
  chapter_count: number
  word_count: number
  progress_chapter: number
  progress_fraction: number
  created_at: string
  last_opened_at: string | null
}

export interface BookFull extends Book {
  toc: TocEntry[]
}

export interface BookPreview {
  upload_id: string
  title: string
  author: string
  language: string
  format: string
  chapter_count: number
  word_count: number
}

export interface DiscoverResult {
  external_id: string
  source: string
  title: string
  authors: string[]
  language: string
  cover_url: string
  summary: string
  available_formats: string[]
  download_url: string
  downloads: Record<string, string>
}

export interface SearchPage {
  results: DiscoverResult[]
  page: number
  has_more: boolean
  errors: string[]
  warnings: string[]
}

export interface InstallJob {
  id: string
  status: 'queued' | 'downloading' | 'parsing' | 'installed' | 'error'
  progress: number
  bytes: number
  total: number | null
  book_id: number | null
  error: string | null
}

export interface LookupResult {
  text: string
  lemma: string
  translation: string
  explanation: string
  pos: string
  ipa: string
  source: 'cache' | 'cache-generic' | 'ai' | 'vocab'
  word_id: number | null
  status: Status | null
  forms: string[]
}

export interface WordContext {
  id: number
  sentence: string
  book_id: number | null
  book_title: string
  created_at: string
}

export interface Word {
  id: number
  lemma: string
  lang: string
  forms: string[]
  is_phrase: boolean
  status: Status
  translation: string
  explanation: string
  pos: string
  ipa: string
  created_at: string
  due_at: string
  reps: number
  contexts: WordContext[]
}

export type Theme = 'light' | 'sepia' | 'dark'

export interface Settings {
  provider: 'gemini' | 'openai' | 'ollama'
  gemini_model: string
  openai_model: string
  ollama_url: string
  ollama_model: string
  src_lang: string
  tgt_lang: string
  theme: Theme
  font_family: string
  font_size: string
  line_height: string
  margin: string
  layout: 'auto' | 'single' | 'spread'
  has_gemini_key: boolean
  has_openai_key: boolean
}

export interface Nuance {
  text: string
  lemma: string
  pos: string
  grammar: string
  synonyms: { word: string; register: string }[]
  trap: string
}

export interface Coverage {
  coverage: number
  saved: number
}
