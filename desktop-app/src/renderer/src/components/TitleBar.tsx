import { BookOpen, Globe, Layers, Library, Minus, Settings as Cog, Square, X, Copy } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'

export type ViewName = 'library' | 'discover' | 'reader' | 'vocab' | 'flashcards'

interface Props {
  view: ViewName
  title?: string
  onNavigate: (v: Exclude<ViewName, 'reader'>) => void
  onSettings: () => void
}

function NavButton(props: { active: boolean; onClick: () => void; icon: ReactNode; label: string }) {
  return (
    <button
      onClick={props.onClick}
      className={`no-drag flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[13px] transition-colors ${
        props.active ? 'bg-panel text-ink' : 'text-muted hover:bg-panel hover:text-ink'
      }`}
    >
      {props.icon}
      {props.label}
    </button>
  )
}

export default function TitleBar({ view, title, onNavigate, onSettings }: Props) {
  const isMac = window.desktop.platform === 'darwin'
  const [maximized, setMaximized] = useState(false)

  useEffect(() => {
    window.desktop.window.isMaximized().then(setMaximized)
    return window.desktop.window.onMaximized(setMaximized)
  }, [])

  return (
    <header
      className="drag flex h-10 shrink-0 select-none items-center gap-1 border-b border-line bg-paper pr-0"
      style={{ paddingLeft: isMac ? 80 : 10 }}
      onDoubleClick={() => !isMac && window.desktop.window.toggleMaximize()}
    >
      <div className="mr-2 flex items-center gap-2 text-[13px] font-semibold text-ink">
        <BookOpen size={16} className="text-accent" />
        <span>StudApl</span>
      </div>
      <NavButton
        active={view === 'library'}
        onClick={() => onNavigate('library')}
        icon={<Library size={14} />}
        label="Library"
      />
      <NavButton
        active={view === 'discover'}
        onClick={() => onNavigate('discover')}
        icon={<Globe size={14} />}
        label="Discover"
      />
      <NavButton
        active={view === 'vocab'}
        onClick={() => onNavigate('vocab')}
        icon={<BookOpen size={14} />}
        label="Vocabulary"
      />
      <NavButton
        active={view === 'flashcards'}
        onClick={() => onNavigate('flashcards')}
        icon={<Layers size={14} />}
        label="Flashcards"
      />

      <div className="min-w-0 flex-1 truncate px-4 text-center text-[13px] text-muted">{title}</div>

      <button
        onClick={onSettings}
        title="Settings"
        className="no-drag mr-1 rounded-md p-1.5 text-muted hover:bg-panel hover:text-ink"
      >
        <Cog size={16} />
      </button>

      {!isMac && (
        <div className="no-drag flex h-full">
          <button
            onClick={() => window.desktop.window.minimize()}
            className="flex w-11 items-center justify-center text-muted hover:bg-panel"
            title="Minimize"
          >
            <Minus size={15} />
          </button>
          <button
            onClick={() => window.desktop.window.toggleMaximize()}
            className="flex w-11 items-center justify-center text-muted hover:bg-panel"
            title={maximized ? 'Restore' : 'Maximize'}
          >
            {maximized ? <Copy size={12} /> : <Square size={12} />}
          </button>
          <button
            onClick={() => window.desktop.window.close()}
            className="flex w-11 items-center justify-center text-muted hover:bg-red-600 hover:text-white"
            title="Close"
          >
            <X size={16} />
          </button>
        </div>
      )}
    </header>
  )
}
