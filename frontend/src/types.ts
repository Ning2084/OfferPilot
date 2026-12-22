export type User = {
  id: string
  email: string
  username: string
}

export type Issue = {
  section: string
  item: string
  type: string
  detail: string
  severity: 'high' | 'medium' | 'low'
}

export type Diagnosis = {
  ok: boolean
  issues: Issue[]
  coverage: Record<string, unknown>
  degraded?: boolean
  degraded_reason?: string | null
}

export type ResumeListItem = {
  resume_id: string
  version: number
  created_at: string
  name?: string | null
  label?: string
  original_filename?: string | null
  age?: number | null
  education_summary?: string | null
  parse_warning_count: number
  issue_count: number
}

export type ResumeDetail = {
  resume_id: string
  user_id: string
  version: number
  source_file: string
  parsed: Record<string, unknown>
  diagnosis: Diagnosis
  created_at: string
}

export type UploadResponse = {
  resume_id: string
  user_id: string
  version: number
  parsed: Record<string, unknown>
  diagnosis: Diagnosis
}

export type ProfileMemory = {
  kind: string
  label: string
  text: string
  ts?: string | null
}

export type Profile = {
  payload: Record<string, unknown>
  summary: string
  memories?: ProfileMemory[]
}
