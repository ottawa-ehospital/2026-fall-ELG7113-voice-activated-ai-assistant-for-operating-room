import { useEffect } from 'react'
import type { ImagingDisplay } from '../types'
import type { ViewState } from '../utils/viewer'
import styles from './ImagingViewer.module.css'
import Viewer3D from './Viewer3D'

interface Props {
  display: ImagingDisplay
  view: ViewState
  onSliceChange: (index: number) => void
  onView: (update: (v: ViewState) => ViewState) => void
}

export default function ImagingViewer({ display, view, onSliceChange, onView }: Props) {
  const { study, slice_index: index, slice_count: count, image_urls: urls } = display

  // Preload every slice so scrolling by voice or slider is instant.
  useEffect(() => {
    urls.forEach((u) => {
      new Image().src = u
    })
  }, [urls])

  return (
    <article className={styles.viewer}>
      <header className={styles.header}>
        <div>
          <h2 className={styles.title}>{study.description}</h2>
          <p className={styles.meta}>
            {study.modality}, {study.time_text} ({study.age_text})
          </p>
        </div>
        <div className={styles.right}>
          <div className={styles.mode} role="group" aria-label="Viewer mode">
            <button data-on={view.mode === '2d'} onClick={() => onView((v) => ({ ...v, mode: '2d' }))}>2D slices</button>
            <button data-on={view.mode === '3d'} onClick={() => onView((v) => ({ ...v, mode: '3d' }))}>3D</button>
          </div>
          {view.mode === '2d' && (
            <div className={styles.counter} aria-live="polite">
              Slice <strong>{index + 1}</strong> of {count}
            </div>
          )}
        </div>
      </header>

      {view.mode === '3d' && <Viewer3D display={display} view={view} onView={onView} />}

      {view.mode === '2d' && (
        <div className={styles.frame}>
          <img className={styles.image} src={urls[index]} alt={`${study.description}, slice ${index + 1} of ${count}`} />
        </div>
      )}

      {view.mode === '2d' && count > 1 && (
        <div className={styles.controls}>
          <button className="btn" onClick={() => onSliceChange(index - 1)} disabled={index === 0}>
            Previous
          </button>
          <input
            className={styles.slider}
            type="range"
            min={0}
            max={count - 1}
            value={index}
            onChange={(e) => onSliceChange(Number(e.target.value))}
            aria-label="Slice"
          />
          <button className="btn" onClick={() => onSliceChange(index + 1)} disabled={index === count - 1}>
            Next
          </button>
        </div>
      )}

      {study.impression && <p className={styles.impression}>{study.impression}</p>}
    </article>
  )
}
