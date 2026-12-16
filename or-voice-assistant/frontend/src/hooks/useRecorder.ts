import { useCallback, useEffect, useRef, useState } from 'react'
import { downsample, encodeWav, mergeChunks, rms } from '../utils/audio'

const TARGET_RATE = 16_000
const CALIBRATE_MS = 400 // measure room noise before deciding what counts as speech
const MIN_THRESHOLD = 0.012
const MAX_THRESHOLD = 0.06

// Runs in the audio thread; forwards raw mono samples to the main thread.
const WORKLET_SOURCE = `
class PcmCapture extends AudioWorkletProcessor {
  process(inputs) {
    const channel = inputs[0] && inputs[0][0]
    if (channel) this.port.postMessage(channel.slice(0))
    return true
  }
}
registerProcessor('pcm-capture', PcmCapture)
`

interface Session {
  stream: MediaStream
  ctx: AudioContext
  node: AudioWorkletNode
  sampleRate: number
  chunks: Float32Array[]
  startedAt: number
  floorSum: number
  floorCount: number
  threshold: number
  speechSeen: boolean
  lastVoiceAt: number
  lastLevelUpdate: number
}

interface Options {
  /** Called with a 16 kHz mono WAV once speech has ended. */
  onAudio: (wav: Blob) => void
  /** Called if recording ended without any speech being heard. */
  onNoSpeech?: () => void
  maxMs?: number
  silenceMs?: number
  noSpeechMs?: number
}

/**
 * Microphone capture with simple voice-activity detection: it starts counting once speech is heard
 * and stops after `silenceMs` of quiet. The speech threshold adapts to the room's noise floor.
 */
export function useRecorder(options: Options) {
  const [listening, setListening] = useState(false)
  const [level, setLevel] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const session = useRef<Session | null>(null)
  const optionsRef = useRef(options)
  useEffect(() => {
    optionsRef.current = options
  })

  /** Stop recording. `send=true` delivers the audio (or "no speech"); `send=false` discards it. */
  const stop = useCallback((send: boolean) => {
    const s = session.current
    if (!s) return
    session.current = null
    s.node.port.onmessage = null
    s.node.disconnect()
    s.stream.getTracks().forEach((t) => t.stop())
    void s.ctx.close()
    setListening(false)
    setLevel(0)
    if (!send) return
    if (!s.speechSeen) {
      optionsRef.current.onNoSpeech?.()
      return
    }
    const samples = downsample(mergeChunks(s.chunks), s.sampleRate, TARGET_RATE)
    optionsRef.current.onAudio(encodeWav(samples, Math.min(TARGET_RATE, s.sampleRate)))
  }, [])

  const start = useCallback(async () => {
    if (session.current) return
    setError(null)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      })
      const ctx = new AudioContext()
      const url = URL.createObjectURL(new Blob([WORKLET_SOURCE], { type: 'application/javascript' }))
      await ctx.audioWorklet.addModule(url)
      URL.revokeObjectURL(url)

      const node = new AudioWorkletNode(ctx, 'pcm-capture')
      const mute = ctx.createGain() // keeps the graph "pulled" without playing the mic back
      mute.gain.value = 0
      ctx.createMediaStreamSource(stream).connect(node)
      node.connect(mute).connect(ctx.destination)

      const now = performance.now()
      const s: Session = {
        stream, ctx, node, sampleRate: ctx.sampleRate, chunks: [], startedAt: now,
        floorSum: 0, floorCount: 0, threshold: MIN_THRESHOLD, speechSeen: false, lastVoiceAt: now, lastLevelUpdate: 0,
      }
      session.current = s
      setListening(true)

      node.port.onmessage = (e: MessageEvent<Float32Array>) => {
        if (session.current !== s) return
        const chunk = e.data
        s.chunks.push(chunk)
        const t = performance.now()
        const loudness = rms(chunk)
        const elapsed = t - s.startedAt
        const { silenceMs = 1200, maxMs = 12_000, noSpeechMs = 6_000 } = optionsRef.current

        if (elapsed < CALIBRATE_MS) {
          s.floorSum += loudness
          s.floorCount += 1
          s.threshold = Math.min(MAX_THRESHOLD, Math.max(MIN_THRESHOLD, (s.floorSum / s.floorCount) * 2.5))
        } else if (loudness > s.threshold) {
          s.speechSeen = true
          s.lastVoiceAt = t
        }

        if (t - s.lastLevelUpdate > 60) {
          s.lastLevelUpdate = t
          setLevel(Math.min(1, loudness * 10))
        }

        if (s.speechSeen && t - s.lastVoiceAt > silenceMs) stop(true)
        else if (!s.speechSeen && elapsed > noSpeechMs) stop(true)
        else if (elapsed > maxMs) stop(true)
      }
    } catch (e) {
      session.current = null
      setListening(false)
      const denied = e instanceof DOMException && (e.name === 'NotAllowedError' || e.name === 'SecurityError')
      setError(
        denied
          ? 'Microphone access was blocked. Allow it in the browser address bar, then try again.'
          : 'Could not start the microphone. Check that one is connected.',
      )
    }
  }, [stop])

  useEffect(() => () => stop(false), [stop])

  return { listening, level, error, start, stop }
}
