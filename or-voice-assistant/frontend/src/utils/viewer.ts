// State and rules for the 3D image viewer. Kept free of React so voice commands and mouse input
// go through exactly the same code, and so it can be unit-tested.
import type { Focus, Plane, UiContext, ViewCommand, VolumeInfo } from '../types'

export type Dims = Pick<VolumeInfo, 'width' | 'height' | 'depth'>

export interface ViewState {
  mode: '2d' | '3d'
  focus: Focus
  yaw: number // degrees; + turns the model to the viewer's right
  pitch: number // degrees; + tips the top toward the viewer
  zoom: number
  cutaway: boolean
  slices: Record<Plane, number> // 0-based position of each cross-section
}

export const DEFAULT_YAW = 20
export const DEFAULT_PITCH = 12
export const MIN_ZOOM = 0.5
export const MAX_ZOOM = 8

/** Physical size of the voxel box relative to its width, so cross-sections are not stretched. */
export const EXTENT = { x: 1, y: 1, z: 0.8 }

const ORIENT: Record<NonNullable<ViewCommand['side']>, [number, number]> = {
  front: [0, 0],
  back: [180, 0],
  right: [90, 0], // looking at the patient's right side
  left: [-90, 0],
  top: [0, 90],
  bottom: [0, -90],
}

export function planeCount(d: Dims, plane: Plane): number {
  return plane === 'axial' ? d.depth : plane === 'coronal' ? d.height : d.width
}

/** The plane that "next slice" moves through: the focused one, or axial when the 3D model is focused. */
export function activePlane(focus: Focus): Plane {
  return focus === 'volume' ? 'axial' : focus
}

export function initialView(dims: Dims | null | undefined): ViewState {
  return {
    mode: '2d',
    focus: 'volume',
    // A flat X-ray starts facing the viewer; a volume starts at a slight angle so it reads as 3D.
    yaw: dims ? DEFAULT_YAW : 0,
    pitch: dims ? DEFAULT_PITCH : 0,
    zoom: 1,
    cutaway: false,
    slices: dims
      ? { axial: dims.depth >> 1, coronal: dims.height >> 1, sagittal: dims.width >> 1 }
      : { axial: 0, coronal: 0, sagittal: 0 },
  }
}

const clamp = (v: number, lo: number, hi: number) => Math.min(Math.max(v, lo), hi)
const wrapDeg = (d: number) => ((((d + 180) % 360) + 360) % 360) - 180

export function rotateBy(v: ViewState, dyaw: number, dpitch: number): ViewState {
  return { ...v, yaw: wrapDeg(v.yaw + dyaw), pitch: clamp(v.pitch + dpitch, -90, 90) }
}

export function zoomBy(v: ViewState, factor: number): ViewState {
  return { ...v, zoom: clamp(v.zoom * factor, MIN_ZOOM, MAX_ZOOM) }
}

export function setSlice(v: ViewState, plane: Plane, index: number, dims: Dims | null | undefined): ViewState {
  const max = dims ? planeCount(dims, plane) - 1 : 0
  return { ...v, slices: { ...v.slices, [plane]: clamp(Math.round(index), 0, max) } }
}

/** Apply an instruction from the backend. Anything except "go back to 2D" opens the 3D viewer. */
export function applyViewCommand(v: ViewState, cmd: ViewCommand, dims: Dims | null | undefined): ViewState {
  if (cmd.op === 'mode') return { ...v, mode: cmd.mode ?? v.mode }
  const open: ViewState = { ...v, mode: '3d' }
  switch (cmd.op) {
    case 'rotate':
      return rotateBy(open, cmd.yaw, cmd.pitch)
    case 'orient': {
      const [yaw, pitch] = ORIENT[cmd.side ?? 'front']
      return { ...open, yaw, pitch }
    }
    case 'zoom':
      return zoomBy(open, cmd.zoom_factor)
    case 'reset':
      return { ...initialView(dims), mode: '3d' }
    case 'focus':
      // A flat X-ray has no cross-sections; keep the single picture in focus.
      return dims ? { ...open, focus: cmd.focus ?? open.focus } : open
    case 'slice':
      return cmd.slice_index == null ? open : setSlice(open, activePlane(open.focus), cmd.slice_index, dims)
    case 'cutaway':
      return { ...open, cutaway: !open.cutaway }
    default:
      return open
  }
}

/** What the backend needs to know about the screen so "next slice" means the right thing. */
export function viewContext(v: ViewState, dims: Dims | null | undefined): Partial<UiContext> {
  if (v.mode !== '3d' || !dims) return { view_mode: '2d' }
  const plane = activePlane(v.focus)
  return {
    view_mode: '3d',
    plane,
    slice_index: v.slices[plane],
    slice_count: planeCount(dims, plane),
  }
}
