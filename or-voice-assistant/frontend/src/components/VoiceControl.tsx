import { useState } from 'react'
import type { Language, Phase, SystemStatus } from '../types'
import styles from './VoiceControl.module.css'

const EXAMPLES = [
  'What was the last blood pressure?',
  'Show the latest CT',
  'Next slice',
  'Rotate left',
  'Zoom in',
  'Show the coronal view',
  'What time did the operation start?',
  'Stapler status',
]

const LANGUAGES: { code: Language; label: string; name: string }[] = [
  { code: 'en', label: 'EN', name: 'English' },
  { code: 'fr', label: 'FR', name: 'Français' },
  { code: 'ar', label: 'ع', name: 'العربية' },
]

const EXAMPLES_BY_LANGUAGE: Record<Language, string[]> = {
  en: [],
  fr: ['Montre-moi la dernière tension', 'Fais pivoter à gauche', 'Zoom avant', 'Coupe numéro sept'],
  ar: ['أرني آخر ضغط دم', 'أدر الصورة إلى اليسار', 'تكبير', 'اذهب إلى الشريحة سبعة'],
}

const PHASE_TEXT: Record<Phase, string> = {
  idle: 'Press Space or tap the circle, then speak',
  listening: 'Listening. Stops when you pause',
  transcribing: 'Reading what you said',
  thinking: 'Finding the answer',
  speaking: 'Speaking',
}

interface Props {
  phase: Phase
  level: number
  error: string | null
  muted: boolean
  status: SystemStatus | null
  language: Language
  onLanguage: (lang: Language) => void
  onToggleListening: () => void
  onToggleMute: () => void
  onSubmitText: (text: string) => void
}

export default function VoiceControl({
  phase, level, error, muted, status, language, onLanguage, onToggleListening, onToggleMute, onSubmitText,
}: Props) {
  const [text, setText] = useState('')
  const busy = phase === 'transcribing' || phase === 'thinking'
  const sttFor = status?.stt_languages?.[language] ?? status?.stt
  const micMissing = status !== null && !!sttFor && !sttFor.available

  const submit = () => {
    onSubmitText(text)
    setText('')
  }

  return (
    <section className={styles.panel} aria-label="Voice control">
      <button
        className={styles.mic}
        data-phase={phase}
        style={{ ['--level' as string]: level }}
        onClick={onToggleListening}
        disabled={busy}
        aria-label={phase === 'listening' ? 'Stop listening' : 'Start listening'}
      >
        <span className={styles.core} />
      </button>

      <p className={styles.phase} role="status">{PHASE_TEXT[phase]}</p>

      <div className={styles.lang} role="group" aria-label="Spoken language">
        {LANGUAGES.map((l) => (
          <button key={l.code} data-on={language === l.code} onClick={() => onLanguage(l.code)} title={l.name} aria-label={l.name}>
            {l.label}
          </button>
        ))}
      </div>
      {language !== 'en' && (
        <p className={styles.note}>
          Speak {language === 'fr' ? 'French' : 'Arabic'}. It is translated to English on this machine before the assistant decides what to do.
        </p>
      )}

      {micMissing && (
        <p className={styles.note}>
          Speech input is not set up for this language ({sttFor?.detail}). You can still type commands below.
        </p>
      )}
      {error && <p className={styles.error} role="alert">{error}</p>}

      <div className={styles.typed}>
        <input
          className="input"
          placeholder="Or type a command"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && submit()}
          aria-label="Type a command"
        />
        <button className="btn btn-primary" onClick={submit} disabled={!text.trim() || busy}>
          Send
        </button>
      </div>

      <div className={styles.examples}>
        {[...(language === 'en' ? EXAMPLES : EXAMPLES_BY_LANGUAGE[language])].map((ex) => (
          <button key={ex} className={styles.chip} dir={language === 'ar' ? 'rtl' : 'ltr'} onClick={() => onSubmitText(ex)} disabled={busy}>
            {ex}
          </button>
        ))}
      </div>

      <label className={styles.mute}>
        <input type="checkbox" checked={muted} onChange={onToggleMute} />
        Mute spoken replies
      </label>
    </section>
  )
}
