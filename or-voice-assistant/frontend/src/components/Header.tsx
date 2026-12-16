import type { CaseInfo, SystemStatus } from '../types'
import { useNow } from '../hooks/useNow'
import styles from './Header.module.css'

interface Props {
  info: CaseInfo | null
  clockOffsetMs: number
  status: SystemStatus | null
  unreachable: boolean
}

function elapsed(startIso: string, nowMs: number): string {
  const total = Math.max(0, Math.floor((nowMs - new Date(startIso).getTime()) / 1000))
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

type Pill = { label: string; state: 'ok' | 'warn' | 'off'; title: string }

function pills(status: SystemStatus | null, unreachable: boolean): Pill[] {
  if (unreachable) return [{ label: 'Backend offline', state: 'off', title: 'Cannot reach the API on port 8000' }]
  if (!status) return [{ label: 'Connecting', state: 'warn', title: '' }]
  const llm: Pill =
    status.intent_mode === 'rules'
      ? { label: 'Rules mode', state: 'ok', title: 'Commands are routed by rules only (INTENT_MODE=rules)' }
      : status.llm.available
        ? { label: status.llm.engine.replace('ollama:', ''), state: 'ok', title: 'Local language model decides what to do' }
        : status.intent_mode === 'llm_only'
          ? { label: 'LLM offline', state: 'off', title: `${status.llm.detail ?? 'LLM unavailable'}. No rules fallback in llm_only mode.` }
          : { label: 'Rules fallback', state: 'warn', title: status.llm.detail ?? 'LLM unavailable' }
  return [
    llm,
    {
      label: 'Mic input',
      state: status.stt.available ? 'ok' : 'off',
      title: status.stt.available ? 'Vosk speech recognition ready' : (status.stt.detail ?? 'Unavailable'),
    },
    {
      label: 'Voice replies',
      state: status.tts.available ? 'ok' : 'off',
      title: status.tts.available ? 'Local speech synthesis ready' : (status.tts.detail ?? 'Unavailable'),
    },
  ]
}

export default function Header({ info, clockOffsetMs, status, unreachable }: Props) {
  const now = useNow(1000)
  const p = info?.patient
  const proc = info?.procedure

  return (
    <header className={styles.header}>
      <div className={styles.patient}>
        {p ? (
          <>
            <h1 className={styles.name}>{p.name}</h1>
            <div className={styles.meta}>
              <span>{p.mrn}</span>
              <span>
                {p.age} y, {p.sex}
              </span>
              {p.blood_type && <span>Blood {p.blood_type}</span>}
            </div>
            <div className={styles.allergy} data-none={p.allergies.length === 0}>
              <strong>Allergies</strong> {p.allergies.length ? p.allergies.join(', ') : 'none known'}
            </div>
          </>
        ) : (
          <h1 className={styles.name}>OR Voice Assistant</h1>
        )}
      </div>

      <div className={styles.case}>
        {proc && (
          <>
            <div className={styles.procedure}>{proc.name}</div>
            <div className={styles.meta}>
              <span>{proc.room}</span>
              <span>{proc.surgeon}</span>
            </div>
            <div className={styles.timer} aria-label="Elapsed operating time">
              {elapsed(proc.start_time, now + clockOffsetMs)}
            </div>
          </>
        )}
      </div>

      <ul className={styles.pills} aria-label="System status">
        {pills(status, unreachable).map((pill) => (
          <li key={pill.label} className={styles.pill} data-state={pill.state} title={pill.title}>
            <span className={styles.dot} />
            {pill.label}
          </li>
        ))}
      </ul>
    </header>
  )
}
