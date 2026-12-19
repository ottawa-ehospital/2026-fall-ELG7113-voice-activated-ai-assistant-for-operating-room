import type { LabsDisplay } from '../types'
import styles from './Records.module.css'

export default function LabsView({ display }: { display: LabsDisplay }) {
  return (
    <div className={styles.card}>
      <h2 className={styles.title}>Laboratory results</h2>
      <table className={styles.table}>
        <thead>
          <tr>
            <th>Test</th>
            <th>Result</th>
            <th>Reference</th>
            <th>Drawn</th>
          </tr>
        </thead>
        <tbody>
          {display.rows.map((r) => (
            <tr key={r.code} data-flag={r.flag ?? 'none'}>
              <td>{r.label}</td>
              <td className={styles.num}>
                {r.value_text} <span className={styles.unit}>{r.unit}</span>
                {r.flag && <span className={styles.flag}>{r.flag === 'H' ? 'High' : 'Low'}</span>}
              </td>
              <td className={styles.dim}>{r.ref_text}</td>
              <td className={styles.dim}>{r.time_text}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
