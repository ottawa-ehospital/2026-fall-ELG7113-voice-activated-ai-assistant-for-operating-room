import type { InfoDisplay } from '../types'
import styles from './Records.module.css'

export default function InfoView({ display }: { display: InfoDisplay }) {
  return (
    <div className={styles.card}>
      <h2 className={styles.title}>{display.title}</h2>
      <dl className={styles.facts}>
        {display.rows.map((r) => (
          <div key={r.label} className={styles.fact} data-emphasis={r.emphasis}>
            <dt>{r.label}</dt>
            <dd>{r.value}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}
