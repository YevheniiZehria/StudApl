import { Check, KeyRound, Loader2, X } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { FONTS, useSettings } from '@/hooks/useSettings'
import { api } from '@/lib/api'
import { LANGS } from '@/lib/languages'
import type { Settings, Theme } from '@/lib/types'

const THEMES: { id: Theme; label: string; bg: string; fg: string }[] = [
  { id: 'light', label: 'Light', bg: '#fbfaf7', fg: '#1f2328' },
  { id: 'sepia', label: 'Sepia', bg: '#f4ecd8', fg: '#3b2f1e' },
  { id: 'dark', label: 'Dark', bg: '#16171b', fg: '#d9d7d1' },
]

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="border-b border-line px-5 py-4">
      <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-muted">{title}</h3>
      <div className="space-y-3">{children}</div>
    </section>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex items-center justify-between gap-3 text-sm">
      <span className="shrink-0 text-ink">{label}</span>
      {children}
    </label>
  )
}

const inputCls =
  'w-48 rounded-md border border-line bg-panel px-2 py-1 text-sm text-ink outline-none focus:border-accent'

function Slider(props: {
  value: string
  min: number
  max: number
  step: number
  onChange: (v: string) => void
  fmt?: (v: number) => string
}) {
  return (
    <div className="flex w-48 items-center gap-2">
      <input
        type="range"
        min={props.min}
        max={props.max}
        step={props.step}
        value={props.value}
        onChange={(e) => props.onChange(e.target.value)}
        className="flex-1 accent-[var(--accent)]"
      />
      <span className="w-10 text-right text-xs tabular-nums text-muted">
        {props.fmt ? props.fmt(Number(props.value)) : props.value}
      </span>
    </div>
  )
}

function KeyField({ has, onSave }: { has: boolean; onSave: (k: string) => Promise<void> }) {
  const [value, setValue] = useState('')
  const [saving, setSaving] = useState(false)
  return (
    <div className="flex w-48 gap-1">
      <input
        type="password"
        placeholder={has ? '•••••••• saved' : 'Paste API key'}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        className={`${inputCls} w-auto min-w-0 flex-1`}
      />
      <button
        disabled={!value || saving}
        onClick={async () => {
          setSaving(true)
          await onSave(value)
          setValue('')
          setSaving(false)
        }}
        className="rounded-md bg-accent px-2 text-white disabled:opacity-40"
        title="Save key (stored encrypted)"
      >
        {saving ? <Loader2 size={14} className="animate-spin" /> : <KeyRound size={14} />}
      </button>
    </div>
  )
}

export default function SettingsPanel({ onClose }: { onClose: () => void }) {
  const { settings, update, reload } = useSettings()
  const [test, setTest] = useState<{ busy?: boolean; ok?: boolean; msg?: string }>({})
  if (!settings) return null
  const s = settings
  const set = (patch: Partial<Settings>) => update(patch)

  const saveKey = async (k: 'gemini_api_key' | 'openai_api_key', v: string) => {
    await window.desktop.saveSecrets({ [k]: v })
    await reload()
  }

  const runTest = async () => {
    setTest({ busy: true })
    try {
      const r = await api<{ translation: string }>('/settings/test', { method: 'POST' })
      setTest({ ok: true, msg: `Works! "break the ice" → ${r.translation}` })
    } catch (e) {
      setTest({ ok: false, msg: (e as Error).message })
    }
  }

  return (
    <>
      <div className="absolute inset-0 top-10 z-40 bg-black/20" onClick={onClose} />
      <aside className="thin-scroll pop-in absolute bottom-0 right-0 top-10 z-50 w-[400px] overflow-y-auto border-l border-line bg-paper shadow-2xl">
        <div className="flex items-center justify-between px-5 py-4">
          <h2 className="text-lg font-semibold">Settings</h2>
          <button onClick={onClose} className="rounded p-1 text-muted hover:bg-panel hover:text-ink">
            <X size={18} />
          </button>
        </div>

        <Section title="Appearance">
          <div className="grid grid-cols-3 gap-2">
            {THEMES.map((t) => (
              <button
                key={t.id}
                onClick={() => set({ theme: t.id })}
                className={`rounded-lg border-2 py-3 text-sm font-medium ${
                  s.theme === t.id ? 'border-accent' : 'border-line'
                }`}
                style={{ background: t.bg, color: t.fg }}
              >
                Aa {t.label}
              </button>
            ))}
          </div>
          <Row label="Font">
            <select
              value={s.font_family}
              onChange={(e) => set({ font_family: e.target.value })}
              className={inputCls}
            >
              {Object.entries(FONTS).map(([id, f]) => (
                <option key={id} value={id}>
                  {f.label}
                </option>
              ))}
            </select>
          </Row>
          <Row label="Font size">
            <Slider value={s.font_size} min={14} max={34} step={1} onChange={(v) => set({ font_size: v })} />
          </Row>
          <Row label="Line spacing">
            <Slider
              value={s.line_height}
              min={1.2}
              max={2.4}
              step={0.1}
              onChange={(v) => set({ line_height: v })}
              fmt={(v) => v.toFixed(1)}
            />
          </Row>
          <Row label="Page margins">
            <Slider value={s.margin} min={16} max={200} step={4} onChange={(v) => set({ margin: v })} />
          </Row>
          <Row label="Page layout">
            <select
              value={s.layout}
              onChange={(e) => set({ layout: e.target.value as Settings['layout'] })}
              className={inputCls}
            >
              <option value="auto">Auto</option>
              <option value="single">Single page</option>
              <option value="spread">Two pages</option>
            </select>
          </Row>
        </Section>

        <Section title="Languages">
          <Row label="Book language">
            <select
              value={s.src_lang}
              onChange={(e) => set({ src_lang: e.target.value })}
              className={inputCls}
            >
              {Object.entries(LANGS).map(([c, n]) => (
                <option key={c} value={c}>
                  {n}
                </option>
              ))}
            </select>
          </Row>
          <Row label="Translate into">
            <select
              value={s.tgt_lang}
              onChange={(e) => set({ tgt_lang: e.target.value })}
              className={inputCls}
            >
              {Object.entries(LANGS).map(([c, n]) => (
                <option key={c} value={c}>
                  {n}
                </option>
              ))}
            </select>
          </Row>
        </Section>

        <Section title="AI explanations">
          <div className="grid grid-cols-3 gap-1 rounded-lg bg-panel p-1 text-sm">
            {(['gemini', 'openai', 'ollama'] as const).map((p) => (
              <button
                key={p}
                onClick={() => set({ provider: p })}
                className={`rounded-md py-1.5 capitalize ${
                  s.provider === p ? 'bg-paper font-medium text-ink shadow-sm' : 'text-muted'
                }`}
              >
                {p === 'openai' ? 'OpenAI' : p}
              </button>
            ))}
          </div>
          {s.provider === 'gemini' && (
            <>
              <Row label="API key">
                <KeyField has={s.has_gemini_key} onSave={(v) => saveKey('gemini_api_key', v)} />
              </Row>
              <Row label="Model">
                <input
                  className={inputCls}
                  defaultValue={s.gemini_model}
                  onBlur={(e) => set({ gemini_model: e.target.value.trim() })}
                />
              </Row>
            </>
          )}
          {s.provider === 'openai' && (
            <>
              <Row label="API key">
                <KeyField has={s.has_openai_key} onSave={(v) => saveKey('openai_api_key', v)} />
              </Row>
              <Row label="Model">
                <input
                  className={inputCls}
                  defaultValue={s.openai_model}
                  onBlur={(e) => set({ openai_model: e.target.value.trim() })}
                />
              </Row>
            </>
          )}
          {s.provider === 'ollama' && (
            <>
              <Row label="Server URL">
                <input
                  className={inputCls}
                  defaultValue={s.ollama_url}
                  onBlur={(e) => set({ ollama_url: e.target.value.trim() })}
                />
              </Row>
              <Row label="Model">
                <input
                  className={inputCls}
                  defaultValue={s.ollama_model}
                  onBlur={(e) => set({ ollama_model: e.target.value.trim() })}
                />
              </Row>
            </>
          )}
          <p className="text-xs text-muted">
            Keys are encrypted with your OS keychain and never leave this computer except to call the
            provider. Looked-up words are cached locally and work offline.
          </p>
          <div className="flex items-center gap-3">
            <button
              onClick={runTest}
              disabled={test.busy}
              className="flex items-center gap-1.5 rounded-md border border-line px-3 py-1.5 text-sm hover:bg-panel"
            >
              {test.busy ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />}
              Test connection
            </button>
          </div>
          {test.msg && (
            <p className={`text-sm ${test.ok ? 'text-emerald-600' : 'text-red-500'}`}>{test.msg}</p>
          )}
        </Section>

        <Section title="Keyboard">
          <ul className="space-y-1 text-sm text-muted">
            <li>
              <kbd className="rounded bg-panel px-1.5">←</kbd>{' '}
              <kbd className="rounded bg-panel px-1.5">→</kbd> turn pages
            </li>
            <li>
              <kbd className="rounded bg-panel px-1.5">Space</kbd> pronounce the selected word
            </li>
            <li>
              <kbd className="rounded bg-panel px-1.5">Esc</kbd> close popups
            </li>
            <li>Click a word, or drag across a phrase, to explain it.</li>
          </ul>
        </Section>
      </aside>
    </>
  )
}
