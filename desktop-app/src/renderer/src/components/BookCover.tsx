import { useEffect, useState } from 'react'
import { apiBlobUrl } from '@/lib/api'

/** Locally cached cover image of a library book (fetched with the auth token). */
export function useCoverUrl(bookId: number, hasCover: boolean): string | null {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    if (!hasCover) return
    let live = true
    apiBlobUrl(`/books/${bookId}/cover`).then((u) => live && setUrl(u))
    return () => {
      live = false
    }
  }, [bookId, hasCover])
  return hasCover ? url : null
}
