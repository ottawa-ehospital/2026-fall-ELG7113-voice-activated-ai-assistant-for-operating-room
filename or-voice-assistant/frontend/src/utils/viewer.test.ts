import { describe, expect, it } from 'vitest'
import type { ViewCommand } from '../types'
import { mprSlice, planeSize } from './volume'
import {
  activePlane, applyViewCommand, initialView, planeCount, rotateBy, viewContext, zoomBy, type Dims,
} from './viewer'

const dims: Dims = { width: 128, height: 100, depth: 64 }
const cmd = (c: Partial<ViewCommand> & Pick<ViewCommand, 'op'>): ViewCommand => ({
  yaw: 0, pitch: 0, side: null, zoom_factor: 1, focus: null, slice_index: null, mode: null, ...c,
})

describe('view state', () => {
  it('starts on the middle slice of each plane', () => {
    expect(initialView(dims).slices).toEqual({ axial: 32, coronal: 50, sagittal: 64 })
  })

  it('rotate turns the model and opens the 3D viewer', () => {
    const v = applyViewCommand(initialView(dims), cmd({ op: 'rotate', yaw: -30 }), dims)
    expect(v.mode).toBe('3d')
    expect(v.yaw).toBe(-10)
  })

  it('yaw wraps and pitch is limited to straight up or down', () => {
    expect(rotateBy(initialView(dims), 200, 0).yaw).toBe(-140)
    expect(rotateBy(initialView(dims), 0, 500).pitch).toBe(90)
  })

  it('zoom multiplies and is clamped', () => {
    let v = initialView(dims)
    v = zoomBy(v, 1.4 ** 2)
    expect(v.zoom).toBeCloseTo(1.96)
    expect(zoomBy(v, 100).zoom).toBe(8)
    expect(zoomBy(v, 0.0001).zoom).toBe(0.5)
  })

  it('orient presets look from each side', () => {
    const side = (s: ViewCommand['side']) => applyViewCommand(initialView(dims), cmd({ op: 'orient', side: s }), dims)
    expect([side('front').yaw, side('front').pitch]).toEqual([0, 0])
    expect(side('back').yaw).toBe(180)
    expect(side('top').pitch).toBe(90)
  })

  it('reset restores the default camera but stays in 3D', () => {
    let v = applyViewCommand(initialView(dims), cmd({ op: 'zoom', zoom_factor: 3 }), dims)
    v = applyViewCommand(v, cmd({ op: 'reset' }), dims)
    expect(v).toMatchObject({ mode: '3d', zoom: 1, yaw: 20, pitch: 12, focus: 'volume' })
  })

  it('focus changes plane; slice moves within the focused plane only', () => {
    let v = applyViewCommand(initialView(dims), cmd({ op: 'focus', focus: 'coronal' }), dims)
    v = applyViewCommand(v, cmd({ op: 'slice', slice_index: 70 }), dims)
    expect(v.slices.coronal).toBe(70)
    expect(v.slices.axial).toBe(32)
  })

  it('slice index is clamped to the plane size', () => {
    let v = applyViewCommand(initialView(dims), cmd({ op: 'focus', focus: 'axial' }), dims)
    v = applyViewCommand(v, cmd({ op: 'slice', slice_index: 999 }), dims)
    expect(v.slices.axial).toBe(63)
  })

  it('with the 3D model focused, slices move through the axial plane', () => {
    expect(activePlane('volume')).toBe('axial')
    const v = applyViewCommand(initialView(dims), cmd({ op: 'slice', slice_index: 10 }), dims)
    expect(v.slices.axial).toBe(10)
  })

  it('a flat X-ray (no volume) ignores plane focus but still rotates', () => {
    let v = applyViewCommand(initialView(null), cmd({ op: 'focus', focus: 'coronal' }), null)
    expect(v.focus).toBe('volume')
    v = applyViewCommand(v, cmd({ op: 'rotate', yaw: 45 }), null)
    expect(v.yaw).toBe(45)
  })

  it('mode 2d returns to the slice viewer without touching the camera', () => {
    let v = applyViewCommand(initialView(dims), cmd({ op: 'rotate', yaw: 45 }), dims)
    v = applyViewCommand(v, cmd({ op: 'mode', mode: '2d' }), dims)
    expect(v.mode).toBe('2d')
    expect(v.yaw).toBe(65)
  })

  it('a flat X-ray starts untilted', () => {
    expect(initialView(null)).toMatchObject({ yaw: 0, pitch: 0 })
  })

  it('cutaway toggles', () => {
    const on = applyViewCommand(initialView(dims), cmd({ op: 'cutaway' }), dims)
    expect(on.cutaway).toBe(true)
    expect(applyViewCommand(on, cmd({ op: 'cutaway' }), dims).cutaway).toBe(false)
  })

  it('context tells the backend which plane and how many slices', () => {
    const v = applyViewCommand(initialView(dims), cmd({ op: 'focus', focus: 'sagittal' }), dims)
    expect(viewContext(v, dims)).toEqual({ view_mode: '3d', plane: 'sagittal', slice_index: 64, slice_count: 128 })
    expect(viewContext(initialView(dims), dims)).toEqual({ view_mode: '2d' })
  })
})

describe('cross-sections', () => {
  // 3 x 2 x 2 grid where each voxel's value encodes its position: x + 10*y + 100*z
  const d: Dims = { width: 3, height: 2, depth: 2 }
  const vol = new Uint8Array(12)
  for (let z = 0; z < 2; z++) for (let y = 0; y < 2; y++) for (let x = 0; x < 3; x++) vol[z * 6 + y * 3 + x] = x + 10 * y + 100 * z
  const gray = (s: ReturnType<typeof mprSlice>) => Array.from({ length: s.data.length / 4 }, (_, i) => s.data[i * 4])

  it('plane sizes', () => {
    expect(planeSize(d, 'axial')).toEqual({ width: 3, height: 2 })
    expect(planeSize(d, 'coronal')).toEqual({ width: 3, height: 2 })
    expect(planeSize(d, 'sagittal')).toEqual({ width: 2, height: 2 })
    expect(planeCount(d, 'sagittal')).toBe(3)
  })
  it('axial fixes z', () => expect(gray(mprSlice(vol, d, 'axial', 1))).toEqual([100, 101, 102, 110, 111, 112]))
  it('coronal fixes y', () => expect(gray(mprSlice(vol, d, 'coronal', 1))).toEqual([10, 11, 12, 110, 111, 112]))
  it('sagittal fixes x', () => expect(gray(mprSlice(vol, d, 'sagittal', 2))).toEqual([2, 12, 102, 112]))
})
