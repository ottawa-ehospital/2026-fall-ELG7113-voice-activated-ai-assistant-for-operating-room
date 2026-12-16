import type { VitalPanel, VitalsDisplay } from '../types'
import styles from './VitalsView.module.css'

function Card({ panel }: { panel: VitalPanel }) {
  const earlier = panel.history.slice(panel.shown_label === 'Latest' ? 1 : 2, 6)
  return (
    <article className={styles.card} data-flag={panel.shown.flag ?? 'none'} data-stale={panel.stale}>
      <header className={styles.top}>
        <h2 className={styles.label}>{panel.label}</h2>
        {panel.shown_label === 'Previous' && <span className={styles.tag}>Previous reading</span>}
        {panel.shown.flag && <span className={styles.flag}>{panel.shown.flag === 'H' ? 'High' : 'Low'}</span>}
      </header>

      <div className={styles.reading}>
        <span className={styles.value}>{panel.shown.value_text}</span>
        <span className={styles.unit}>{panel.unit}</span>
      </div>

      <p className={styles.when}>
        Recorded {panel.shown.time_text}, {panel.shown.age_text}
      </p>
      {panel.stale && <p className={styles.stale}>This reading is out of date. Check the monitor.</p>}

      {earlier.length > 0 && (
        <ul className={styles.history} aria-label={`Earlier ${panel.label} readings`}>
          {earlier.map((r, i) => (
            <li key={i}>
              <span>{r.value_text}</span>
              <span>{r.time_text}</span>
            </li>
          ))}
        </ul>
      )}
    </article>
  )
}

export default function VitalsView({ display }: { display: VitalsDisplay }) {
  const single = display.panels.length === 1
  return (
    <div className={styles.grid} data-single={single}>
      {display.panels.map((p) => (
        <Card key={p.code} panel={p} />
      ))}
    </div>
  )
}
