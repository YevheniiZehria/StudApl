export const LANGS: Record<string, string> = {
  en: 'English',
  ro: 'Romanian',
  ru: 'Russian',
  uk: 'Ukrainian',
  de: 'German',
  fr: 'French',
  es: 'Spanish',
  it: 'Italian',
  pt: 'Portuguese',
  pl: 'Polish',
  nl: 'Dutch',
  tr: 'Turkish',
  zh: 'Chinese',
  ja: 'Japanese',
}

export function langName(code: string): string {
  return LANGS[code] ?? code.toUpperCase()
}
