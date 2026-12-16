import axios from 'axios'
import type { CaseInfo, CommandResponse, Language, SystemStatus, UiContext } from '../types'

// One axios instance for the whole app. Components never call axios directly.
const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? '/api',
  timeout: 30_000,
})

export async function getStatus(): Promise<SystemStatus> {
  const { data } = await api.get<SystemStatus>('/status')
  return data
}

export async function getCase(): Promise<CaseInfo> {
  const { data } = await api.get<CaseInfo>('/case')
  return data
}

export async function sendCommand(
  text: string,
  context: UiContext,
  language: Language = 'en',
): Promise<CommandResponse> {
  const { data } = await api.post<CommandResponse>('/voice/command', { text, context, language })
  return data
}

/** `language` picks the Vosk model on the server (en / fr / ar). */
export async function transcribeAudio(wav: Blob, language: Language = 'en'): Promise<string> {
  const { data } = await api.post<{ text: string }>('/voice/transcribe', wav, {
    headers: { 'Content-Type': 'audio/wav' },
    params: { lang: language },
  })
  return data.text
}

/** Raw 8-bit voxels of a CT volume (x fastest, then y, then z). */
export async function fetchVolume(url: string): Promise<Uint8Array> {
  const { data } = await api.get<ArrayBuffer>(url, {
    baseURL: '', // `url` already starts with /api (it comes from the backend's display payload)
    responseType: 'arraybuffer',
    timeout: 60_000,
  })
  return new Uint8Array(data)
}

/** Local text-to-speech: returns playable audio synthesised by the backend. */
export async function speak(text: string): Promise<Blob> {
  const { data } = await api.post<Blob>('/voice/speak', { text }, { responseType: 'blob' })
  return data
}

/** Best human-readable message from a failed request. */
export function errorMessage(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail
    if (typeof detail === 'string') return detail
    if (!err.response) return 'Cannot reach the backend. Is it running on port 8000?'
  }
  return fallback
}
