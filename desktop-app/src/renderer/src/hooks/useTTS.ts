import { useCallback, useEffect, useState } from 'react'

const LOCALES: Record<string, string> = { en: 'en-US', de: 'de-DE', fr: 'fr-FR', es: 'es-ES', it: 'it-IT' }

/** Text-to-speech via the OS voices exposed by Chromium's Web Speech API. */
export function useTTS(lang: string) {
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>(() => speechSynthesis.getVoices())

  useEffect(() => {
    const h = () => setVoices(speechSynthesis.getVoices())
    speechSynthesis.addEventListener('voiceschanged', h)
    return () => speechSynthesis.removeEventListener('voiceschanged', h)
  }, [])

  return useCallback(
    (text: string) => {
      speechSynthesis.cancel()
      const u = new SpeechSynthesisUtterance(text)
      u.lang = LOCALES[lang] ?? lang
      u.voice =
        voices.find((v) => v.lang === u.lang && v.localService) ??
        voices.find((v) => v.lang.startsWith(lang)) ??
        null
      u.rate = 0.95
      speechSynthesis.speak(u)
    },
    [lang, voices],
  )
}
