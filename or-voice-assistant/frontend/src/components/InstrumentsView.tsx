import type { InstrumentStatus, InstrumentsDisplay } from '../types'
import styles from './Records.module.css'

const LABEL: Record<InstrumentStatus, string> = {
  ready: 'Ready',
  in_use: 'In use',
  attention: 'Needs attention',
  fault: 'Fault',
}

export default function InstrumentsView({ display }: { display: InstrumentsDisplay }) {
  return (
    <div className={styles.card}>
      <h2 className={styles.title}>Instruments and equipment</h2>
      <ul className={styles.list}>
        {display.rows.map((r) => (
          <li key={r.name} className={styles.item} data-status={r.status}>
            <div>
              <div className={styles.itemName}>{r.name}</div>
              <div className={styles.dim}>
                {r.detail}
                {r.uses_remaining !== null && `, ${r.uses_remaining} uses left`}
              </div>
            </div>
            <span className={styles.status} data-status={r.status}>
              {LABEL[r.status]}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}
