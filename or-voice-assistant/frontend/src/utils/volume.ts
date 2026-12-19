// Cross-sections (multi-planar reconstruction) cut from the voxel grid in the browser.
import type { Plane } from '../types'
import type { Dims } from './viewer'

export interface Slice2D {
  width: number
  height: number
  data: Uint8ClampedArray<ArrayBuffer> // RGBA
}

/** Size of the image for each plane: axial is x by y, coronal x by z, sagittal y by z. */
export function planeSize(d: Dims, plane: Plane): { width: number; height: number } {
  return plane === 'axial'
    ? { width: d.width, height: d.height }
    : plane === 'coronal'
      ? { width: d.width, height: d.depth }
      : { width: d.height, height: d.depth }
}

export function mprSlice(vol: Uint8Array, d: Dims, plane: Plane, index: number): Slice2D {
  const { width, height } = planeSize(d, plane)
  const out = new Uint8ClampedArray(new ArrayBuffer(width * height * 4))
  const plane2d = d.width * d.height
  let o = 0
  for (let r = 0; r < height; r++) {
    for (let c = 0; c < width; c++) {
      let src: number
      if (plane === 'axial') src = index * plane2d + r * d.width + c // z=index, y=row, x=col
      else if (plane === 'coronal') src = r * plane2d + index * d.width + c // z=row, y=index, x=col
      else src = r * plane2d + c * d.width + index // z=row, y=col, x=index
      const v = vol[src] ?? 0
      out[o++] = v
      out[o++] = v
      out[o++] = v
      out[o++] = 255
    }
  }
  return { width, height, data: out }
}
