import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api } from '@/lib/api'
import type { Settings } from '@/lib/types'

interface Ctx {
  settings: Settings | null
  error: string | null
  update: (patch: Partial<Settings>) => Promise<void>
  reload: () => Promise<void>
}

const SettingsContext = createContext<Ctx | null>(null)

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<Settings | null>(null)
  const [error, setError] = useState<string | null>(null)

  const reload = useCallback(async () => {
    try {
      setSettings(await api<Settings>('/settings'))
      setError(null)
    } catch (e) {
      setError((e as Error).message)
    }
  }, [])

  useEffect(() => {
    reload()
  }, [reload])

  useEffect(() => {
    if (settings) document.documentElement.dataset.theme = settings.theme
  }, [settings])

  const update = useCallback(async (patch: Partial<Settings>) => {
    setSettings((s) => (s ? { ...s, ...patch } : s)) // optimistic
    const values: Record<string, unknown> = { ...patch }
    delete values.has_gemini_key
    delete values.has_openai_key
    if (Object.keys(values).length)
      setSettings(await api<Settings>('/settings', { method: 'PUT', json: values }))
  }, [])

  return (
    <SettingsContext.Provider value={{ settings, error, update, reload }}>
      {children}
    </SettingsContext.Provider>
  )
}

export function useSettings(): Ctx {
  const ctx = useContext(SettingsContext)
  if (!ctx) throw new Error('useSettings outside provider')
  return ctx
}

export const FONTS: Record<string, { label: string; css: string }> = {
  serif: { label: 'Georgia', css: "Georgia, 'Times New Roman', serif" },
  book: { label: 'Palatino', css: "'Palatino Linotype', Palatino, 'Book Antiqua', serif" },
  sans: { label: 'Sans', css: "system-ui, 'Segoe UI', Roboto, sans-serif" },
  readable: { label: 'Verdana', css: 'Verdana, Tahoma, sans-serif' },
  mono: { label: 'Mono', css: "Consolas, 'SF Mono', Menlo, monospace" },
}
