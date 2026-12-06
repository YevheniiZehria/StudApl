import { highlightParts } from '@/lib/text'

export default function Highlighted({ sentence, forms }: { sentence: string; forms: string[] }) {
  return (
    <>
      {highlightParts(sentence, forms).map((p, i) =>
        p.hit ? (
          <mark key={i} className="rounded bg-amber-400/35 px-0.5 font-semibold text-ink">
            {p.t}
          </mark>
        ) : (
          <span key={i}>{p.t}</span>
        ),
      )}
    </>
  )
}
