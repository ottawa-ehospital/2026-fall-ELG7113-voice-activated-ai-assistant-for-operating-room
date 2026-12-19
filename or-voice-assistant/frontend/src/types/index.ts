// Mirrors backend/models.py. Keep the two in sync.

export interface VitalReading {
  value_text: string
  time_text: string
  age_text: string
  flag: string | null
}

export interface VitalPanel {
  code: string
  label: string
  unit: string
  shown: VitalReading
  shown_label: 'Latest' | 'Previous'
  history: VitalReading[] // newest first, includes the shown reading
  stale: boolean
}

export interface VitalsDisplay {
  kind: 'vitals'
  panels: VitalPanel[]
}

export interface StudyInfo {
  id: string
  modality: string
  description: string
  time_text: string
  age_text: string
  impression: string | null
}

export interface VolumeInfo {
  url: string
  width: number // x, patient right -> left
  height: number // y, anterior -> posterior
  depth: number // z, head -> feet
}

export interface ImagingDisplay {
  kind: 'imaging'
  study: StudyInfo
  slice_index: number
  slice_count: number
  image_urls: string[]
  volume?: VolumeInfo | null // CT has one; a single X-ray projection does not
}

export interface LabRow {
  code: string
  label: string
  value_text: string
  unit: string
  flag: string | null
  ref_text: string
  time_text: string
}

export interface LabsDisplay {
  kind: 'labs'
  rows: LabRow[]
}

export type InstrumentStatus = 'ready' | 'in_use' | 'attention' | 'fault'

export interface InstrumentRow {
  name: string
  category: string
  status: InstrumentStatus
  detail: string
  uses_remaining: number | null
}

export interface InstrumentsDisplay {
  kind: 'instruments'
  rows: InstrumentRow[]
}

export interface InfoRow {
  label: string
  value: string
  emphasis: boolean
}

export interface InfoDisplay {
  kind: 'info'
  title: string
  rows: InfoRow[]
}

export type Display = VitalsDisplay | ImagingDisplay | LabsDisplay | InstrumentsDisplay | InfoDisplay

export type Language = 'en' | 'fr' | 'ar'
export type Plane = 'axial' | 'coronal' | 'sagittal'
export type Focus = 'volume' | Plane

export interface UiContext {
  display_kind: string | null
  study_id: string | null
  slice_index: number | null
  view_mode?: '2d' | '3d' | null
  plane?: Focus | null
  slice_count?: number | null
}

/** An instruction for the image viewer, sent by the backend when you speak a view command. */
export interface ViewCommand {
  op: 'rotate' | 'orient' | 'zoom' | 'reset' | 'focus' | 'slice' | 'mode' | 'cutaway'
  yaw: number
  pitch: number
  side: 'front' | 'back' | 'left' | 'right' | 'top' | 'bottom' | null
  zoom_factor: number
  focus: Focus | null
  slice_index: number | null
  mode: '2d' | '3d' | null
}

export interface CommandResponse {
  transcript: string
  ok: boolean
  tool: string | null
  args: Record<string, unknown>
  source: 'llm' | 'rules' | 'none'
  speech: string
  display: Display | null
  latency_ms: number
  llm_ms: number | null
  notice: string | null
  view?: ViewCommand | null
  language?: Language
  translated?: string | null
  translation_engine?: string | null
  translation_ms?: number | null
}

export interface PatientBanner {
  id: string
  name: string
  mrn: string
  age: number
  sex: string
  blood_type: string | null
  allergies: string[]
}

export interface ProcedureInfo {
  id: string
  name: string
  surgeon: string
  anesthesiologist: string
  scrub_nurse: string
  room: string
  start_time: string
  status: string
}

export interface CaseInfo {
  patient: PatientBanner
  procedure: ProcedureInfo
  server_time: string
}

export interface ComponentStatus {
  available: boolean
  engine: string
  detail: string | null
}

export interface SystemStatus {
  llm: ComponentStatus
  stt: ComponentStatus
  stt_languages?: Record<string, ComponentStatus>
  translation?: ComponentStatus | null
  tts: ComponentStatus
  intent_mode: string
}

export type Phase = 'idle' | 'listening' | 'transcribing' | 'thinking' | 'speaking'

export interface LogEntry {
  id: number
  via: 'voice' | 'text'
  response: CommandResponse
}
