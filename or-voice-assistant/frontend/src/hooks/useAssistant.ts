import { useCallback, useEffect, useRef, useState } from 'react'
import { errorMessage, sendCommand, speak, transcribeAudio } from '../api/client'
import type { Display, Language, LogEntry, Phase, UiContext } from '../types'
import {
  applyViewCommand, initialView, viewContext, type ViewState,
} from '../utils/viewer'
import { useRecorder } from './useRecorder'

function contextFrom(display: Display | null, view: ViewState): UiContext {
  if (display?.kind === 'imaging') {
    return {
      display_kind: 'imaging',
      study_id: display.study.id,
      slice_index: display.slice_index,
      ...viewContext(view, display.volume),
    }
  }
  return { display_kind: display?.kind ?? null, study_id: null, slice_index: null }
}

const LANGUAGE_KEY = 'or-assistant.language'

function savedLanguage(): Language {
  try {
    const v = localStorage.getItem(LANGUAGE_KEY)
    return v === 'fr' || v === 'ar' ? v : 'en'
  } catch {
    return 'en' // storage can be blocked; English is the safe default
  }
}

/**
 * The whole voice loop in one place:
 *   microphone -> /voice/transcribe -> /voice/command -> show result + /voice/speak
 * Typed commands skip the first step.
 */
export function useAssistant() {
  const [stage, setStage] = useState<Phase>('idle')
  const [display, setDisplay] = useState<Display | null>(null)
  const [log, setLog] = useState<LogEntry[]>([])
  const [error, setError] = useState<string | null>(null)
  const [muted, setMuted] = useState(false)
  const [language, setLanguageState] = useState<Language>(savedLanguage)
  const [view, setView] = useState<ViewState>(() => initialView(null))

  const displayRef = useRef(display)
  const viewRef = useRef(view)
  const languageRef = useRef(language)
  const mutedRef = useRef(muted)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const nextId = useRef(1)
  useEffect(() => {
    displayRef.current = display
    viewRef.current = view
    languageRef.current = language
    mutedRef.current = muted
  })

  const stopSpeaking = useCallback(() => {
    audioRef.current?.pause()
    audioRef.current = null
  }, [])

  const say = useCallback(async (text: string) => {
    if (mutedRef.current) {
      setStage('idle')
      return
    }
    setStage('speaking')
    try {
      const url = URL.createObjectURL(await speak(text))
      const audio = new Audio(url)
      audioRef.current = audio
      await new Promise<void>((resolve) => {
        audio.onended = () => resolve()
        audio.onerror = () => resolve()
        audio.play().catch(() => resolve())
      })
      URL.revokeObjectURL(url)
    } catch {
      // Voice output is unavailable; the answer is still on screen and in the log.
    } finally {
      audioRef.current = null
      setStage('idle')
    }
  }, [])

  const run = useCallback(
    async (text: string, via: 'voice' | 'text') => {
      setError(null)
      setStage('thinking')
      try {
        const response = await sendCommand(text, contextFrom(displayRef.current, viewRef.current), languageRef.current)
        setLog((prev) => [{ id: nextId.current++, via, response }, ...prev].slice(0, 30))
        // A new study starts from a fresh camera; a view command then acts on whichever study is showing.
        let shown = displayRef.current
        let nextView = viewRef.current
        if (response.display) {
          const d = response.display
          const sameStudy = d.kind === 'imaging' && shown?.kind === 'imaging' && d.study.id === shown.study.id
          shown = d
          if (d.kind === 'imaging' && !sameStudy) nextView = initialView(d.volume)
          setDisplay(d)
        }
        if (response.view && shown?.kind === 'imaging') {
          nextView = applyViewCommand(nextView, response.view, shown.volume)
        }
        if (nextView !== viewRef.current) setView(nextView)
        await say(response.speech)
      } catch (e) {
        setError(errorMessage(e, 'The assistant could not answer that.'))
        setStage('idle')
      }
    },
    [say],
  )

  const onAudio = useCallback(
    async (wav: Blob) => {
      setStage('transcribing')
      try {
        const text = await transcribeAudio(wav, languageRef.current)
        if (!text) {
          setError("I couldn't make out any words. Try again, closer to the microphone.")
          setStage('idle')
          return
        }
        await run(text, 'voice')
      } catch (e) {
        setError(errorMessage(e, 'Speech recognition failed.'))
        setStage('idle')
      }
    },
    [run],
  )

  const recorder = useRecorder({
    onAudio,
    onNoSpeech: () => {
      setError('No speech heard. Press the microphone and speak after it lights up.')
      setStage('idle')
    },
  })

  const toggleListening = useCallback(async () => {
    if (recorder.listening) {
      recorder.stop(true)
      return
    }
    stopSpeaking()
    setError(null)
    await recorder.start()
  }, [recorder, stopSpeaking])

  const submitText = useCallback(
    (text: string) => {
      const trimmed = text.trim()
      if (!trimmed) return
      stopSpeaking()
      void run(trimmed, 'text')
    },
    [run, stopSpeaking],
  )

  /** Lets the on-screen slider and voice commands share one source of truth for the current slice. */
  const setSlice = useCallback((index: number) => {
    setDisplay((d) =>
      d?.kind === 'imaging' ? { ...d, slice_index: Math.min(Math.max(index, 0), d.slice_count - 1) } : d,
    )
  }, [])

  /** Mouse, slider and voice all edit the same view state. */
  const updateView = useCallback((update: (v: ViewState) => ViewState) => setView(update), [])

  const setLanguage = useCallback((lang: Language) => {
    setLanguageState(lang)
    try {
      localStorage.setItem(LANGUAGE_KEY, lang)
    } catch {
      // Not remembered across reloads; the choice still applies now.
    }
  }, [])

  return {
    phase: recorder.listening ? ('listening' as Phase) : stage,
    level: recorder.level,
    display,
    log,
    error: error ?? recorder.error,
    muted,
    setMuted,
    toggleListening,
    submitText,
    setSlice,
    view,
    updateView,
    language,
    setLanguage,
  }
}
