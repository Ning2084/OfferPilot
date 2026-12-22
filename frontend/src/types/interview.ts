export type InterviewScores = {
  accuracy: number
  structure: number
  depth: number
  expression: number
}

export type InterviewRound = {
  index: number
  track: string
  q: string
  a?: string
  followup?: string
  followup_a?: string
  scores?: InterviewScores
  advice?: string
}

export type InterviewSession = {
  interview_id: string
  resume_id?: string | null
  jd_id?: string | null
  difficulty: string
  status: string
  current_index: number
  awaiting_followup: boolean
  question?: string | null
  followup?: string | null
  total_questions: number
  rounds: InterviewRound[]
  summary?: {
    overall?: number
    by_dimension?: Record<string, number>
    weak_tracks?: string[]
    highlights?: string[]
    actions?: string[]
  } | null
  last_scores?: InterviewScores | null
  last_advice?: string | null
  phase?: string
  degraded?: boolean
}

export type InterviewListItem = {
  interview_id: string
  status: string
  difficulty: string
  created_at?: string
  overall?: number
  answered: number
  total: number
}
