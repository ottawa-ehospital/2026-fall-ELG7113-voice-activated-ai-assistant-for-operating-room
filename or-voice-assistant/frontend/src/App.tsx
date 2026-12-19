import { useEffect } from 'react'
import CommandLog from './components/CommandLog'
import Header from './components/Header'
import Stage from './components/Stage'
import VoiceControl from './components/VoiceControl'
import { useAssistant } from './hooks/useAssistant'
import { useCase } from './hooks/useCase'
import { useSystemStatus } from './hooks/useSystemStatus'
import styles from './App.module.css'

export default function App() {
  const { info, error: caseError, clockOffsetMs } = useCase()
  const { status, unreachable } = useSystemStatus()
  const assistant = useAssistant()
  const { toggleListening } = assistant

  // Space toggles the microphone, so a foot pedal mapped to Space gives true hands-free use.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.code !== 'Space' || e.repeat) return
      const tag = (e.target as HTMLElement | null)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || tag === 'BUTTON') return
      e.preventDefault()
      void toggleListening()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [toggleListening])

  return (
    <div className={styles.layout}>
      <Header info={info} clockOffsetMs={clockOffsetMs} status={status} unreachable={unreachable} />
      <main className={styles.main}>
        <div>
          {caseError && <div className={styles.error}>{caseError}</div>}
          <Stage display={assistant.display} view={assistant.view} onSliceChange={assistant.setSlice} onView={assistant.updateView} />
        </div>
        <aside className={styles.side}>
          <VoiceControl
            phase={assistant.phase}
            level={assistant.level}
            error={assistant.error}
            muted={assistant.muted}
            status={status}
            language={assistant.language}
            onLanguage={assistant.setLanguage}
            onToggleListening={() => void toggleListening()}
            onToggleMute={() => assistant.setMuted((m) => !m)}
            onSubmitText={assistant.submitText}
          />
          <CommandLog entries={assistant.log} />
        </aside>
      </main>
      <footer className={styles.footer}>
        Prototype with synthetic data. Not a medical device. Do not use for clinical decisions.
      </footer>
    </div>
  )
}
