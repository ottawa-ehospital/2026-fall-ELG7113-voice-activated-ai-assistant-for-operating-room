import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import * as client from './api/client'
import type { CommandResponse } from './types'

// Mock the API layer so tests never touch the network.
vi.mock('./api/client', () => ({
  getStatus: vi.fn(),
  getCase: vi.fn(),
  sendCommand: vi.fn(),
  transcribeAudio: vi.fn(),
  speak: vi.fn(),
  fetchVolume: vi.fn(),
  errorMessage: (_: unknown, fallback: string) => fallback,
}))

const bpResponse: CommandResponse = {
  transcript: 'what was the last blood pressure',
  ok: true,
  tool: 'get_vitals',
  args: { vital: 'bp' },
  source: 'rules',
  speech: 'Latest blood pressure was 118 over 74, recorded 2 minutes ago.',
  latency_ms: 12,
  llm_ms: null,
  notice: null,
  display: {
    kind: 'vitals',
    panels: [
      {
        code: 'bp', label: 'Blood pressure', unit: 'mmHg', shown_label: 'Latest', stale: false,
        shown: { value_text: '118/74', time_text: '1:58 PM', age_text: '2 minutes ago', flag: null },
        history: [{ value_text: '118/74', time_text: '1:58 PM', age_text: '2 minutes ago', flag: null }],
      },
    ],
  },
}

const ctResponse: CommandResponse = {
  ...bpResponse,
  transcript: 'show the latest ct',
  tool: 'show_imaging',
  speech: 'Showing the latest CT abdomen and pelvis with contrast, from 3 days ago.',
  display: {
    kind: 'imaging',
    study: {
      id: 'study-ct-abdpel', modality: 'CT', description: 'CT abdomen and pelvis with contrast',
      time_text: 'Oct 27, 1:00 PM', age_text: '3 days ago', impression: null,
    },
    slice_index: 4,
    slice_count: 8,
    image_urls: Array.from({ length: 8 }, (_, i) => `/api/images/study-ct-abdpel/0${i}.png`),
  },
}

beforeEach(() => {
  localStorage.clear()
  vi.mocked(client.getStatus).mockResolvedValue({
    llm: { available: true, engine: 'ollama:qwen2.5:7b', detail: null },
    stt: { available: false, engine: 'vosk', detail: 'model missing' },
    tts: { available: true, engine: 'pyttsx3', detail: null },
    intent_mode: 'llm',
  })
  vi.mocked(client.getCase).mockResolvedValue({
    patient: {
      id: 'pt-001', name: 'Daniel Whitaker', mrn: 'MRN-0048213', age: 58, sex: 'male',
      blood_type: 'A positive', allergies: ['Latex (mild)'],
    },
    procedure: {
      id: 'proc-001', name: 'Robotic-assisted sigmoid colectomy', surgeon: 'Dr. Elena Marsh',
      anesthesiologist: 'Dr. Kwame Boateng', scrub_nurse: 'R. Okafor', room: 'OR 4',
      start_time: new Date(Date.now() - 3_600_000).toISOString(), status: 'in-progress',
    },
    server_time: new Date().toISOString(),
  })
  vi.mocked(client.speak).mockRejectedValue(new Error('no audio in tests'))
})

describe('App', () => {
  it('shows the patient banner with allergies and system status', async () => {
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Daniel Whitaker' })).toBeInTheDocument()
    expect(screen.getByText(/Latex \(mild\)/)).toBeInTheDocument()
    expect(await screen.findByText('qwen2.5:7b')).toBeInTheDocument()
    expect(screen.getByText(/Speech input is not set up/)).toBeInTheDocument()
  })

  it('answers a typed command on screen and in the log', async () => {
    vi.mocked(client.sendCommand).mockResolvedValue(bpResponse)
    render(<App />)
    await userEvent.type(screen.getByLabelText('Type a command'), 'what was the last blood pressure{Enter}')

    expect(await screen.findByText('118/74')).toBeInTheDocument()
    expect(screen.getByText(bpResponse.speech)).toBeInTheDocument()
    expect(client.sendCommand).toHaveBeenCalledWith(
      'what was the last blood pressure',
      { display_kind: null, study_id: null, slice_index: null },
      'en',
    )
  })

  it('sends the on-screen slice as context so "next slice" knows where it is', async () => {
    vi.mocked(client.sendCommand).mockResolvedValueOnce(ctResponse)
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'Show the latest CT' }))
    expect(await screen.findByText('CT abdomen and pelvis with contrast')).toBeInTheDocument()

    vi.mocked(client.sendCommand).mockResolvedValueOnce({ ...bpResponse, display: null, speech: 'Slice 6 of 8.' })
    await userEvent.click(screen.getByRole('button', { name: 'Next slice' }))
    await waitFor(() =>
      expect(client.sendCommand).toHaveBeenLastCalledWith('Next slice', {
        display_kind: 'imaging', study_id: 'study-ct-abdpel', slice_index: 4, view_mode: '2d',
      }, 'en'),
    )
  })

  it('moves the slice when the Next button is used', async () => {
    vi.mocked(client.sendCommand).mockResolvedValueOnce(ctResponse)
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'Show the latest CT' }))
    await screen.findByText('CT abdomen and pelvis with contrast')
    await userEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByText('6')).toBeInTheDocument()
  })

  it('shows an error when the backend is unreachable', async () => {
    vi.mocked(client.sendCommand).mockRejectedValue(new Error('network'))
    render(<App />)
    await userEvent.type(screen.getByLabelText('Type a command'), 'vitals{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent('could not answer')
  })

  describe('languages', () => {
    it('sends the chosen language and shows the translation in the log', async () => {
      vi.mocked(client.sendCommand).mockResolvedValue({
        ...bpResponse, transcript: 'Quelle est la dernière tension', language: 'fr',
        translated: 'what is last blood pressure', translation_engine: 'glossary',
      })
      render(<App />)
      await userEvent.click(screen.getByRole('button', { name: 'Français' }))
      await userEvent.type(screen.getByLabelText('Type a command'), 'Quelle est la dernière tension{Enter}')
      expect(await screen.findByText(/Translated \(glossary\): what is last blood pressure/)).toBeInTheDocument()
      expect(vi.mocked(client.sendCommand).mock.calls[0][2]).toBe('fr')
    })
  })

  describe('3D viewer', () => {
    const volume = { url: '/api/images/study-ct-abdpel/volume.bin', width: 4, height: 4, depth: 4 }
    const ct3d = { ...ctResponse, display: { ...ctResponse.display!, volume } as CommandResponse['display'] }

    it('a voice rotate command opens the 3D viewer and later commands report the 3D context', async () => {
      vi.mocked(client.fetchVolume).mockResolvedValue(new Uint8Array(64))
      vi.mocked(client.sendCommand).mockResolvedValueOnce(ct3d)
      render(<App />)
      await userEvent.click(screen.getByRole('button', { name: 'Show the latest CT' }))
      await screen.findByText('CT abdomen and pelvis with contrast')

      vi.mocked(client.sendCommand).mockResolvedValueOnce({
        ...bpResponse, tool: 'control_view', display: null, speech: 'Rotating left 30 degrees.',
        view: { op: 'rotate', yaw: -30, pitch: 0, side: null, zoom_factor: 1, focus: null, slice_index: null, mode: null },
      })
      await userEvent.click(screen.getByRole('button', { name: 'Rotate left' }))
      expect(await screen.findByTestId('viewer3d')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: '3D' }).getAttribute('data-on')).toBe('true')

      vi.mocked(client.sendCommand).mockResolvedValueOnce({ ...bpResponse, display: null })
      await userEvent.type(screen.getByLabelText('Type a command'), 'next slice{Enter}')
      await waitFor(() =>
        expect(client.sendCommand).toHaveBeenLastCalledWith('next slice', expect.objectContaining({
          view_mode: '3d', plane: 'axial', slice_index: 2, slice_count: 4,
        }), 'en'),
      )
    })

    it('a slice command moves the focused plane', async () => {
      vi.mocked(client.fetchVolume).mockResolvedValue(new Uint8Array(64))
      vi.mocked(client.sendCommand).mockResolvedValueOnce(ct3d)
      render(<App />)
      await userEvent.click(screen.getByRole('button', { name: 'Show the latest CT' }))
      await screen.findByText('CT abdomen and pelvis with contrast')
      await userEvent.click(screen.getByRole('button', { name: '3D' }))
      await screen.findByTestId('viewer3d')

      vi.mocked(client.sendCommand).mockResolvedValueOnce({
        ...bpResponse, display: null, speech: 'Axial slice 4 of 4.',
        view: { op: 'slice', yaw: 0, pitch: 0, side: null, zoom_factor: 1, focus: null, slice_index: 3, mode: null },
      })
      await userEvent.type(screen.getByLabelText('Type a command'), 'last slice{Enter}')
      expect(await screen.findByRole('button', { name: /Axial 4\/4/ })).toBeInTheDocument()
    })

    it('an X-ray without a volume can still be tilted', async () => {
      const xr = { ...ctResponse, display: { ...ctResponse.display!, volume: null, slice_count: 1, slice_index: 0 } as CommandResponse['display'] }
      vi.mocked(client.sendCommand).mockResolvedValueOnce(xr)
      render(<App />)
      await userEvent.click(screen.getByRole('button', { name: 'Show the latest CT' }))
      await screen.findByText('CT abdomen and pelvis with contrast')
      await userEvent.click(screen.getByRole('button', { name: '3D' }))
      expect(await screen.findByText(/single flat image/)).toBeInTheDocument()
    })
  })
})
