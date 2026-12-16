import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { fetchVolume } from '../api/client'
import type { ImagingDisplay, Plane } from '../types'
import { mprSlice, planeSize } from '../utils/volume'
import { VolumeRenderer, webgl2Supported } from '../utils/volumeGl'
import {
  EXTENT, activePlane, planeCount, rotateBy, setSlice, zoomBy, type ViewState,
} from '../utils/viewer'
import styles from './Viewer3D.module.css'

interface Props {
  display: ImagingDisplay
  view: ViewState
  onView: (update: (v: ViewState) => ViewState) => void
}

const PLANES: Plane[] = ['axial', 'coronal', 'sagittal']
const LABEL: Record<Plane, string> = { axial: 'Axial', coronal: 'Coronal', sagittal: 'Sagittal' }
// Width / height of each cross-section as it appears on screen (physical proportions).
const ASPECT: Record<Plane, number> = {
  axial: EXTENT.x / EXTENT.y,
  coronal: EXTENT.x / EXTENT.z,
  sagittal: EXTENT.y / EXTENT.z,
}

type Loaded = { state: 'loading' } | { state: 'error'; message: string } | { state: 'ready'; voxels: Uint8Array }

function useVoxels(url: string | undefined): Loaded {
  const [loaded, setLoaded] = useState<{ url: string; result: Loaded } | null>(null)
  useEffect(() => {
    if (!url) return
    let alive = true
    fetchVolume(url)
      .then((voxels) => alive && setLoaded({ url, result: { state: 'ready', voxels } }))
      .catch(() => alive && setLoaded({ url, result: { state: 'error', message: 'Could not load the 3D volume.' } }))
    return () => {
      alive = false
    }
  }, [url])
  return loaded && loaded.url === url ? loaded.result : { state: 'loading' }
}

/** One cross-section drawn from the voxel grid. */
function Mpr({ voxels, display, plane, view, focused, onFocus, onView }: {
  voxels: Uint8Array
  display: ImagingDisplay
  plane: Plane
  view: ViewState
  focused: boolean
  onFocus: () => void
  onView: Props['onView']
}) {
  const dims = display.volume!
  const ref = useRef<HTMLCanvasElement>(null)
  const index = view.slices[plane]
  const { width, height } = planeSize(dims, plane)

  useEffect(() => {
    const ctx = ref.current?.getContext('2d')
    if (!ctx) return
    const img = mprSlice(voxels, dims, plane, index)
    ctx.putImageData(new ImageData(img.data, img.width, img.height), 0, 0)
  }, [voxels, dims, plane, index])

  // Crosshair = where the other two cross-sections cut this one, as a percentage of the image.
  const pct = (i: number, n: number) => `${((i + 0.5) / n) * 100}%`
  const { axial, coronal, sagittal } = view.slices
  const lines =
    plane === 'axial'
      ? { x: pct(sagittal, dims.width), y: pct(coronal, dims.height) }
      : plane === 'coronal'
        ? { x: pct(sagittal, dims.width), y: pct(axial, dims.depth) }
        : { x: pct(coronal, dims.height), y: pct(axial, dims.depth) }

  const place = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!focused) return onFocus()
    const r = e.currentTarget.getBoundingClientRect()
    const fx = Math.min(Math.max((e.clientX - r.left) / r.width, 0), 0.999)
    const fy = Math.min(Math.max((e.clientY - r.top) / r.height, 0), 0.999)
    onView((v) => {
      if (plane === 'axial') return setSlice(setSlice(v, 'sagittal', fx * dims.width, dims), 'coronal', fy * dims.height, dims)
      if (plane === 'coronal') return setSlice(setSlice(v, 'sagittal', fx * dims.width, dims), 'axial', fy * dims.depth, dims)
      return setSlice(setSlice(v, 'coronal', fx * dims.height, dims), 'axial', fy * dims.depth, dims)
    })
  }

  return (
    <div
      className={styles.box}
      style={{ ['--aspect' as string]: ASPECT[plane], transform: focused ? `scale(${view.zoom})` : undefined }}
      onPointerDown={place}
      onWheel={(e) => focused && onView((v) => setSlice(v, plane, v.slices[plane] + (e.deltaY > 0 ? 1 : -1), dims))}
      data-testid={`mpr-${plane}`}
    >
      <canvas ref={ref} className={styles.mpr} width={width} height={height} aria-label={`${LABEL[plane]} cross-section`} />
      <span className={styles.vline} style={{ left: lines.x }} />
      <span className={styles.hline} style={{ top: lines.y }} />
    </div>
  )
}

/** The 3D model: ray-marched in WebGL, with eased camera moves so a voice command glides instead of jumping. */
function VolumePane({ voxels, display, view, onView }: { voxels: Uint8Array } & Props) {
  const dims = display.volume!
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const rendererRef = useRef<VolumeRenderer | null>(null)
  const cam = useRef({ yaw: 20, pitch: 12, zoom: 1 }) // what is on screen right now (eases toward the view state)
  const raf = useRef(0)
  const params = useRef({ cutaway: false, cut: [0, 0, 0] as [number, number, number] })
  const [supported] = useState(webgl2Supported)

  const draw = useCallback(() => {
    rendererRef.current?.render({ ...cam.current, ...params.current })
  }, [])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || !supported) return
    try {
      rendererRef.current = new VolumeRenderer(canvas, dims, voxels)
    } catch (e) {
      console.error('3D renderer failed to start', e)
      return
    }
    draw()
    const ro = new ResizeObserver(draw)
    ro.observe(canvas)
    return () => {
      ro.disconnect()
      rendererRef.current?.dispose()
      rendererRef.current = null
    }
  }, [dims, voxels, draw, supported])

  // Glide the on-screen camera toward the requested one.
  useEffect(() => {
    const t = { yaw: view.yaw, pitch: view.pitch, zoom: view.zoom }
    const step = () => {
      const c = cam.current
      const dyaw = ((((t.yaw - c.yaw + 180) % 360) + 360) % 360) - 180 // shortest way round
      const dpitch = t.pitch - c.pitch
      const dz = Math.log(t.zoom / c.zoom)
      c.yaw += dyaw * 0.22
      c.pitch += dpitch * 0.22
      c.zoom *= Math.exp(dz * 0.22)
      const done = Math.abs(dyaw) < 0.05 && Math.abs(dpitch) < 0.05 && Math.abs(dz) < 0.002
      if (done) Object.assign(c, t)
      draw()
      if (!done) raf.current = requestAnimationFrame(step)
    }
    raf.current = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf.current)
  }, [view.yaw, view.pitch, view.zoom, draw])

  useEffect(() => {
    params.current = {
      cutaway: view.cutaway,
      cut: [
        (view.slices.sagittal + 0.5) / dims.width,
        (view.slices.coronal + 0.5) / dims.height,
        (view.slices.axial + 0.5) / dims.depth,
      ],
    }
    draw()
  }, [view.cutaway, view.slices, dims, draw])

  const drag = useRef<{ x: number; y: number } | null>(null)

  if (!supported) {
    return <p className={styles.note}>3D rendering needs WebGL2, which this browser does not provide. The cross-sections still work.</p>
  }
  return (
    <canvas
      ref={canvasRef}
      className={styles.gl}
      data-testid="volume-canvas"
      aria-label="3D volume. Drag to rotate, scroll to zoom."
      onPointerDown={(e) => {
        drag.current = { x: e.clientX, y: e.clientY }
        e.currentTarget.setPointerCapture(e.pointerId)
      }}
      onPointerMove={(e) => {
        if (!drag.current) return
        const dx = e.clientX - drag.current.x, dy = e.clientY - drag.current.y
        drag.current = { x: e.clientX, y: e.clientY }
        onView((v) => rotateBy(v, dx * 0.5, dy * 0.5))
      }}
      onPointerUp={() => (drag.current = null)}
      onPointerCancel={() => (drag.current = null)}
      onWheel={(e) => onView((v) => zoomBy(v, e.deltaY > 0 ? 1 / 1.12 : 1.12))}
    />
  )
}

/** A flat projection (X-ray) has no depth, so it is shown as a plane that can be tilted and zoomed. */
function PlanePane({ display, view, onView }: Props) {
  const drag = useRef<{ x: number; y: number } | null>(null)
  return (
    <div
      className={styles.tiltStage}
      onPointerDown={(e) => {
        drag.current = { x: e.clientX, y: e.clientY }
        e.currentTarget.setPointerCapture(e.pointerId)
      }}
      onPointerMove={(e) => {
        if (!drag.current) return
        const dx = e.clientX - drag.current.x, dy = e.clientY - drag.current.y
        drag.current = { x: e.clientX, y: e.clientY }
        onView((v) => rotateBy(v, dx * 0.5, dy * 0.5))
      }}
      onPointerUp={() => (drag.current = null)}
      onWheel={(e) => onView((v) => zoomBy(v, e.deltaY > 0 ? 1 / 1.12 : 1.12))}
    >
      <img
        className={styles.tilt}
        src={display.image_urls[0]}
        alt={display.study.description}
        draggable={false}
        style={{ transform: `rotateX(${-view.pitch}deg) rotateY(${-view.yaw}deg) scale(${view.zoom})` }}
      />
    </div>
  )
}

export default function Viewer3D({ display, view, onView }: Props) {
  const voxels = useVoxels(display.volume?.url)
  const dims = display.volume
  const plane = activePlane(view.focus)
  const count = dims ? planeCount(dims, plane) : 0
  const hint = useMemo(
    () => (dims ? 'Say: “rotate left”, “zoom in”, “show the coronal view”, “slice 30”, “reset”' : 'Say: “rotate right”, “zoom in”, “reset”'),
    [dims],
  )

  if (!dims) {
    return (
      <div className={styles.wrap}>
        <div className={styles.single}><PlanePane display={display} view={view} onView={onView} /></div>
        <p className={styles.hint}>This X-ray is a single flat image, so it has no cross-sections. It can be tilted and zoomed. {hint}</p>
      </div>
    )
  }
  if (voxels.state !== 'ready') {
    return <p className={styles.note}>{voxels.state === 'loading' ? 'Loading the 3D volume…' : voxels.message}</p>
  }

  const focusOn = (f: ViewState['focus']) => onView((v) => ({ ...v, focus: f }))

  return (
    <div className={styles.wrap}>
      <div className={styles.grid} data-focus={view.focus} data-testid="viewer3d">
        <section className={styles.pane} data-focused={view.focus === 'volume'} data-pane="volume">
          <button className={styles.tag} onClick={() => focusOn('volume')}>3D model</button>
          <VolumePane voxels={voxels.voxels} display={display} view={view} onView={onView} />
          <span className={styles.readout}>
            Yaw {Math.round(view.yaw)}° · Pitch {Math.round(view.pitch)}° · Zoom {view.zoom.toFixed(1)}×
          </span>
        </section>
        {PLANES.map((p) => (
          <section key={p} className={styles.pane} data-focused={view.focus === p} data-pane={p}>
            <button className={styles.tag} onClick={() => focusOn(p)}>
              {LABEL[p]} {view.slices[p] + 1}/{planeCount(dims, p)}
            </button>
            <Mpr voxels={voxels.voxels} display={display} plane={p} view={view} focused={view.focus === p}
              onFocus={() => focusOn(p)} onView={onView} />
          </section>
        ))}
      </div>

      <div className={styles.controls}>
        <button className="btn" onClick={() => onView((v) => setSlice(v, plane, v.slices[plane] - 1, dims))} disabled={view.slices[plane] === 0}>
          Previous
        </button>
        <input
          className={styles.slider}
          type="range"
          min={0}
          max={count - 1}
          value={view.slices[plane]}
          onChange={(e) => onView((v) => setSlice(v, plane, Number(e.target.value), dims))}
          aria-label={`${LABEL[plane]} slice`}
        />
        <button className="btn" onClick={() => onView((v) => setSlice(v, plane, v.slices[plane] + 1, dims))} disabled={view.slices[plane] >= count - 1}>
          Next
        </button>
        <label className={styles.check}>
          <input type="checkbox" checked={view.cutaway} onChange={() => onView((v) => ({ ...v, cutaway: !v.cutaway }))} />
          Cut-away
        </label>
      </div>
      <p className={styles.hint}>{hint}</p>
    </div>
  )
}
