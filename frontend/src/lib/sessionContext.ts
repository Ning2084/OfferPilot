/**
 * 模块选择偏好（轻量缓存）。
 * 进入条件以 DB 事实为准：见 /api/meta/workspace 与 useWorkspaceGates。
 */

const ACTIVE_RESUME_KEY = 'offerpilot_active_resume_id'
const SELECTED_JD_KEY = 'offerpilot_selected_jd_id'

/** @deprecated kept for one-release cleanup of old dual-track keys */
const LEGACY_KEYS = [
  'offerpilot_resume_ready_id',
  'offerpilot_active_match_v1',
  'offerpilot_pending_match_v1',
  'offerpilot_match_history_v2',
] as const

export type MatchPayload = {
  jd_id?: string | null
  resume_id: string
  title?: string | null
  parsed: Record<string, unknown>
  match: {
    score: number
    breakdown: Record<string, number>
    gaps: { type: string; item: string; detail: string }[]
  }
}

export type WorkspaceResume = {
  resume_id: string
  label: string
  version: number
  issue_count: number
  created_at?: string | null
}

export type WorkspaceJob = {
  jd_id: string
  title: string
  company?: string | null
  match_score?: number | null
  matched_resume_id?: string | null
  gap_count?: number
  created_at?: string | null
  match?: {
    resume_id?: string
    score?: number
    breakdown?: Record<string, number>
    gaps?: { type: string; item: string; detail: string }[]
  } | null
  parsed?: Record<string, unknown>
}

export type WorkspaceGates = {
  has_resume: boolean
  has_match: boolean
  can_resume: boolean
  can_jd: boolean
  can_gap: boolean
  can_interview: boolean
}

export type WorkspaceState = {
  resume: WorkspaceResume | null
  jobs: WorkspaceJob[]
  gates: WorkspaceGates
}

export function purgeLegacyModuleKeys() {
  try {
    for (const k of LEGACY_KEYS) sessionStorage.removeItem(k)
  } catch {
    /* ignore */
  }
}

export function clearModuleSession() {
  try {
    sessionStorage.removeItem(ACTIVE_RESUME_KEY)
    sessionStorage.removeItem(SELECTED_JD_KEY)
    purgeLegacyModuleKeys()
  } catch {
    /* ignore */
  }
}

/** 当前选中的简历（与 DB 最新简历应对齐；hydrate 时写入） */
export function getActiveResumeId(): string | null {
  try {
    return sessionStorage.getItem(ACTIVE_RESUME_KEY)
  } catch {
    return null
  }
}

export function setActiveResumeId(id: string | null) {
  try {
    if (!id) sessionStorage.removeItem(ACTIVE_RESUME_KEY)
    else sessionStorage.setItem(ACTIVE_RESUME_KEY, id)
  } catch {
    /* ignore */
  }
}

export function getSelectedJdId(): string | null {
  try {
    return sessionStorage.getItem(SELECTED_JD_KEY)
  } catch {
    return null
  }
}

export function setSelectedJdId(id: string | null) {
  try {
    if (!id) sessionStorage.removeItem(SELECTED_JD_KEY)
    else sessionStorage.setItem(SELECTED_JD_KEY, id)
  } catch {
    /* ignore */
  }
}

/** 用 workspace 事实同步本地选择；登出后重新登录可恢复 */
export function hydrateSelectionFromWorkspace(ws: WorkspaceState) {
  purgeLegacyModuleKeys()
  if (ws.resume?.resume_id) setActiveResumeId(ws.resume.resume_id)
  else setActiveResumeId(null)

  const selected = getSelectedJdId()
  const stillValid = selected && ws.jobs.some((j) => j.jd_id === selected)
  if (stillValid) return
  if (ws.jobs[0]?.jd_id) setSelectedJdId(ws.jobs[0].jd_id)
  else setSelectedJdId(null)
}

/** DB 事实门控：有结构化简历即可（顺序第 1 步） */
export function hasResumeFact(ws?: WorkspaceState | null): boolean {
  return !!ws?.gates.has_resume
}

/** DB 事实门控：当前简历下至少 1 个已匹配岗位（顺序第 2 步） */
export function hasMatchFact(ws?: WorkspaceState | null): boolean {
  return !!ws?.gates.has_match
}

/** @deprecated use hasResumeFact(workspace) */
export function hasActiveResume(): boolean {
  return !!getActiveResumeId()
}

/** @deprecated use hasMatchFact(workspace) */
export function hasActiveMatch(): boolean {
  return false
}
