import { useEffect, useRef, useState } from 'react'

interface Recognition {
  lang: string
  start: () => void
  abort: () => void
  onresult: ((event: { results: { transcript: string }[][] }) => void) | null
  onerror: ((event: { error?: string }) => void) | null
  onend: (() => void) | null
}

/** One spoken phrase at a time, through the browser's own speech recognition. */
export function useSpeech(onText: (text: string) => void, onProblem: (message: string) => void) {
  const [listening, setListening] = useState(false)
  const active = useRef<Recognition | null>(null)

  useEffect(() => () => active.current?.abort(), [])

  const toggle = () => {
    if (active.current) {
      active.current.abort()
      return
    }
    const browser = window as unknown as Record<string, (new () => Recognition) | undefined>
    const Recognizer = browser.SpeechRecognition ?? browser.webkitSpeechRecognition
    if (!Recognizer) {
      onProblem('This browser has no speech recognition. Please type your request.')
      return
    }
    try {
      const recognition = new Recognizer()
      recognition.lang = 'en-US'
      recognition.onresult = (event) => onText(event.results[0][0].transcript)
      recognition.onerror = (event) => {
        if (event.error !== 'aborted') onProblem(`Speech recognition: ${event.error ?? 'check microphone permission'}`)
      }
      recognition.onend = () => {
        active.current = null
        setListening(false)
      }
      recognition.start()
      active.current = recognition
      setListening(true)
    } catch {
      onProblem('Could not start speech recognition. Please type your request.')
    }
  }

  return { listening, toggle }
}
