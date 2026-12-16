import type { LogEntry } from '../types'
import styles from './CommandLog.module.css'

export default function CommandLog({ entries }: { entries: LogEntry[] }) {
  if (entries.length === 0) return null
  return (
    <section className={styles.log} aria-label="Conversation">
      <h2 className={styles.heading}>Recent</h2>
      <ol className={styles.list}>
        {entries.map(({ id, via, response: r }) => (
          <li key={id} className={styles.entry} data-ok={r.ok}>
            <p className={styles.said} dir={r.language === 'ar' ? 'rtl' : 'ltr'}>
              {via === 'voice' ? 'Heard' : 'Typed'}: {r.transcript}
            </p>
            {r.translated && (
              <p className={styles.translated}>
                Translated{r.translation_engine ? ` (${r.translation_engine})` : ''}: {r.translated}
              </p>
            )}
            <p className={styles.reply}>{r.speech}</p>
            <p className={styles.meta}>
              {r.tool ?? 'no tool'}
              {r.source !== 'none' && `, chosen by ${r.source === 'llm' ? 'language model' : 'rules'}`}
              {`, ${r.latency_ms} ms`}
            </p>
            {r.notice && <p className={styles.notice}>{r.notice}</p>}
          </li>
        ))}
      </ol>
    </section>
  )
}
