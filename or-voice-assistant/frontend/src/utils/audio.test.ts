import { describe, expect, it } from 'vitest'
import { downsample, encodeWav, mergeChunks, rms } from './audio'

describe('audio helpers', () => {
  it('merges chunks in order', () => {
    const out = mergeChunks([new Float32Array([1, 2]), new Float32Array([3])])
    expect(Array.from(out)).toEqual([1, 2, 3])
  })

  it('computes rms loudness', () => {
    expect(rms(new Float32Array([0, 0, 0]))).toBe(0)
    expect(rms(new Float32Array([0.5, -0.5]))).toBeCloseTo(0.5)
    expect(rms(new Float32Array([]))).toBe(0)
  })

  it('downsamples 48k to 16k by averaging', () => {
    const input = new Float32Array([1, 1, 1, 0, 0, 0])
    expect(Array.from(downsample(input, 48000, 16000))).toEqual([1, 0])
  })

  it('leaves audio alone when already at or below the target rate', () => {
    const input = new Float32Array([0.1, 0.2])
    expect(downsample(input, 16000, 16000)).toBe(input)
  })

  it('encodes a valid mono 16-bit WAV header', async () => {
    const wav = encodeWav(new Float32Array([0, 1, -1]), 16000)
    const view = new DataView(await wav.arrayBuffer())
    const tag = (o: number) => String.fromCharCode(...[0, 1, 2, 3].map((i) => view.getUint8(o + i)))
    expect(wav.type).toBe('audio/wav')
    expect(wav.size).toBe(44 + 3 * 2)
    expect([tag(0), tag(8), tag(36)]).toEqual(['RIFF', 'WAVE', 'data'])
    expect(view.getUint16(22, true)).toBe(1) // mono
    expect(view.getUint32(24, true)).toBe(16000)
    expect(view.getUint16(34, true)).toBe(16) // bits
    expect(view.getInt16(44 + 2, true)).toBe(0x7fff) // +1.0 clamps to max
    expect(view.getInt16(44 + 4, true)).toBe(-0x8000)
  })
})
