import type { Display } from '../types'
import type { ViewState } from '../utils/viewer'
import ImagingViewer from './ImagingViewer'
import InfoView from './InfoView'
import InstrumentsView from './InstrumentsView'
import LabsView from './LabsView'
import VitalsView from './VitalsView'
import styles from './Stage.module.css'

interface Props {
  display: Display | null
  view: ViewState
  onSliceChange: (index: number) => void
  onView: (update: (v: ViewState) => ViewState) => void
}

/** The big area that shows whatever the last command asked for. */
export default function Stage({ display, view, onSliceChange, onView }: Props) {
  if (!display) {
    return (
      <section className={styles.empty} aria-label="Display">
        <h2>Ask for what you need</h2>
        <p>Answers appear here and are read aloud.</p>
        <ul>
          <li>“What was the last blood pressure?”</li>
          <li>“Show the latest CT”, then “next slice”</li>
          <li>“Rotate left”, “zoom in”, “show the coronal view”</li>
          <li>“What time did the operation start?”</li>
          <li>“Stapler status”</li>
        </ul>
      </section>
    )
  }

  return (
    <section className={styles.stage} aria-label="Display">
      {display.kind === 'vitals' && <VitalsView display={display} />}
      {display.kind === 'imaging' && <ImagingViewer display={display} view={view} onSliceChange={onSliceChange} onView={onView} />}
      {display.kind === 'labs' && <LabsView display={display} />}
      {display.kind === 'instruments' && <InstrumentsView display={display} />}
      {display.kind === 'info' && <InfoView display={display} />}
    </section>
  )
}
