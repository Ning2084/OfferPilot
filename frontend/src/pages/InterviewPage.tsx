import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { ModuleConsole } from '../components/ModuleConsole'
import { displayJobTitle } from '../lib/jobTitle'
import { resumeDisplayName } from '../lib/resumeLabel'
import { getActiveResumeId, getSelectedJdId, setSelectedJdId } from '../lib/sessionContext'
import { useWorkspace } from '../lib/useWorkspace'
import type { ResumeListItem } from '../types'

type JdListItem = {
  jd_id: string
  title?: string | null
  stack_count: number
  match_score?: number | null
}

type Scores = {
  accuracy: number
  structure: number
  depth: number
  expression: number
}

type Round = {
  index: number
  track: string
  q: string
  a?: string
  followup?: string
  followup_a?: string
  scores?: Scores
  advice?: string
}

type InterviewSession = {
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
  rounds: Round[]
  summary?: {
    overall?: number
    by_dimension?: Record<string, number>
    weak_tracks?: string[]
    highlights?: string[]
    actions?: string[]
  } | null
  last_scores?: Scores | null
  last_advice?: string | null
  phase?: string
  degraded?: boolean
}

type InterviewListItem = {
  interview_id: string
  status: string
  difficulty: string
  created_at?: string
  overall?: number
  answered: number
  total: number
}

const STEPS = [
  { id: 'prepare', label: '准备' },
  { id: 'question', label: '出题' },
  { id: 'followup', label: '追问' },
  { id: 'score', label: '评分' },
  { id: 'review', label: '复盘' },
]

export function InterviewPage() {
  const qc = useQueryClient()
  const [resumeId, setResumeId] = useState('')
  const [jdId, setJdId] = useState('')
  const [difficulty, setDifficulty] = useState('medium')
  const [session, setSession] = useState<InterviewSession | null>(null)
  const [answer, setAnswer] = useState('')
  const [degradedReason, setDegradedReason] = useState<string | null>(null)

  const workspace = useWorkspace()
  const resumes = useQuery({
    queryKey: ['resumes'],
    queryFn: () => api<ResumeListItem[]>('/api/resume'),
  })
  const jds = useQuery({
    queryKey: ['jds'],
    queryFn: () => api<JdListItem[]>('/api/jd'),
  })
  const history = useQuery({
    queryKey: ['interviews'],
    queryFn: () => api<InterviewListItem[]>('/api/interview'),
  })

  const resumeReady = !!workspace.data?.gates.has_resume
  const matchReady = !!workspace.data?.gates.has_match
  const activatedResumeId = workspace.data?.resume?.resume_id || getActiveResumeId() || ''
  const activeResumeId = resumeId || activatedResumeId || ''
  const matchJdId = getSelectedJdId() || workspace.data?.jobs?.[0]?.jd_id || ''
  const activeJdId = jdId || matchJdId || ''
  const jobOptions = workspace.data?.jobs?.length
    ? workspace.data.jobs.map((j) => ({
        jd_id: j.jd_id,
        title: j.title,
        stack_count: 0,
        match_score: j.match_score,
      }))
    : jds.data || []

  const deleteMut = useMutation({
    mutationFn: (id: string) => api(`/api/interview/${id}`, { method: 'DELETE' }),
    onSuccess: (_data, id) => {
      if (session?.interview_id === id) setSession(null)
      qc.invalidateQueries({ queryKey: ['interviews'] })
    },
  })
  const clearAllMut = useMutation({
    mutationFn: () => api<{ deleted_count?: number }>('/api/interview', { method: 'DELETE' }),
    onSuccess: () => {
      setSession(null)
      qc.invalidateQueries({ queryKey: ['interviews'] })
    },
  })

  const startMut = useMutation({
    mutationFn: () =>
      api<InterviewSession>('/api/interview/start', {
        method: 'POST',
        body: JSON.stringify({
          resume_id: activeResumeId || null,
          jd_id: activeJdId || null,
          difficulty,
        }),
      }),
    onSuccess: (data) => {
      setSession(data)
      setAnswer('')
      if (data.degraded) setDegradedReason('出题使用了规则题库（可配置 DeepSeek 增强）')
      qc.invalidateQueries({ queryKey: ['interviews'] })
    },
  })

  const answerMut = useMutation({
    mutationFn: () =>
      api<InterviewSession>(`/api/interview/${session!.interview_id}/answer`, {
        method: 'POST',
        body: JSON.stringify({ answer }),
      }),
    onSuccess: (data) => {
      setSession(data)
      setAnswer('')
      if (data.degraded) setDegradedReason('评分降级：规则打分')
    },
  })

  const finishMut = useMutation({
    mutationFn: () =>
      api<InterviewSession>(`/api/interview/${session!.interview_id}/finish`, {
        method: 'POST',
        body: JSON.stringify({}),
      }),
    onSuccess: (data) => {
      setSession(data)
      qc.invalidateQueries({ queryKey: ['interviews'] })
      qc.invalidateQueries({ queryKey: ['profile'] })
    },
  })

  const finished = session?.status === 'finished' || session?.phase === 'finished_questions'
  const prompt = session?.awaiting_followup ? session.followup : session?.question

  let activeStep = 'prepare'
  if (session?.status === 'finished') activeStep = 'review'
  else if (session?.last_scores) activeStep = 'score'
  else if (session?.awaiting_followup) activeStep = 'followup'
  else if (session) activeStep = 'question'

  const doneSteps = [
    ...(session ? ['prepare', 'question'] : []),
    ...(session?.awaiting_followup || session?.last_scores ? ['followup'] : []),
    ...(session?.last_scores ? ['score'] : []),
    ...(session?.status === 'finished' ? ['review'] : []),
  ]

  const ctxResumeId = session ? String(session.resume_id || activeResumeId || '') : ''
  const ctxJdId = session ? String(session.jd_id || activeJdId || '') : ''
  const resumeRow = (resumes.data || []).find((r) => r.resume_id === ctxResumeId)
  const ctxResume = resumeRow ? resumeDisplayName(resumeRow) : ''
  const jdRow = jobOptions.find((j) => j.jd_id === ctxJdId)
  const ctxJd = jdRow ? displayJobTitle(jdRow.title) : ''
  const diffLabel =
    difficulty === 'easy' ? '简单' : difficulty === 'hard' ? '困难' : '中等'

  return (
    <ModuleConsole
      className="module-page"
      title="模拟面试"
      steps={STEPS}
      activeStepId={activeStep}
      doneStepIds={doneSteps}
      degradedReason={degradedReason}
      hideChat
      contextLines={
        session
          ? [
              `简历：${ctxResume || '当前简历'}`,
              `岗位：${ctxJd || '当前岗位'}`,
              `进度：${session.current_index + 1}/${session.total_questions}`,
              `难度：${diffLabel}`,
            ]
          : ['简历：', '岗位：', '进度：尚未开始', `难度：${diffLabel}`]
      }
    >
      {!resumeReady && (
        <div className="warn">
          请先完成 <Link to="/resume">简历分析</Link> 上传并解析简历。
        </div>
      )}
      {resumeReady && !matchReady && (
        <div className="warn">
          请先完成 <Link to="/jd">岗位匹配</Link>，有匹配岗位后方可开始面试。
        </div>
      )}

      <section className="panel">
        <h2>开始一轮面试</h2>
        <div className="gap-controls">
          <label>
            简历
            <select value={activeResumeId} onChange={(e) => setResumeId(e.target.value)}>
              {(resumes.data || []).map((r) => (
                <option key={r.resume_id} value={r.resume_id}>
                  {resumeDisplayName(r)}
                </option>
              ))}
            </select>
          </label>
          <label>
            岗位
            <select
              value={activeJdId}
              onChange={(e) => {
                setJdId(e.target.value)
                setSelectedJdId(e.target.value || null)
              }}
            >
              {jobOptions.map((j) => (
                <option key={j.jd_id} value={j.jd_id}>
                  {displayJobTitle(j.title)}
                  {'match_score' in j && j.match_score != null ? ` · ${j.match_score}分` : ''}
                </option>
              ))}
            </select>
          </label>
          <label>
            难度
            <select value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
              <option value="easy">easy（3题）</option>
              <option value="medium">medium（4题）</option>
              <option value="hard">hard（5题）</option>
            </select>
          </label>
        </div>
        <div className="row-between" style={{ marginTop: 12 }}>
          <span className="muted">建议完整作答，便于生成更有用的复盘</span>
          <button
            type="button"
            disabled={startMut.isPending || !resumeReady || !matchReady || !activeJdId}
            onClick={() => startMut.mutate()}
          >
            {startMut.isPending ? '准备中…' : '开始面试'}
          </button>
        </div>
        {startMut.isError && <p className="error">{(startMut.error as Error).message}</p>}
      </section>

      {session && (
        <section className="panel">
          <div className="row-between">
            <h2>
              进行中 · 第 {Math.min(session.current_index + 1, session.total_questions)} /{' '}
              {session.total_questions} 题
            </h2>
            <span className="pill">{session.status}</span>
          </div>

          {!finished && prompt && (
            <>
              <p className="interview-q">
                {session.awaiting_followup ? '追问：' : '题目：'}
                {prompt}
              </p>
              <textarea
                value={answer}
                onChange={(e) => setAnswer(e.target.value)}
                rows={6}
                placeholder="用 STAR 或「背景→行动→结果」作答…"
                style={{ width: '100%', padding: 12, borderRadius: 10, border: '1px solid var(--line)' }}
              />
              <div className="row-between" style={{ marginTop: 12 }}>
                <span className="muted">{session.last_advice || '提交后可能进入一层追问'}</span>
                <button
                  type="button"
                  disabled={answerMut.isPending || !answer.trim()}
                  onClick={() => answerMut.mutate()}
                >
                  {answerMut.isPending ? '提交中…' : '提交回答'}
                </button>
              </div>
              {session.last_scores && (
                <p className="muted" style={{ marginTop: 8 }}>
                  上一题评分：准确 {session.last_scores.accuracy} · 结构 {session.last_scores.structure} ·
                  深度 {session.last_scores.depth} · 表达 {session.last_scores.expression}
                </p>
              )}
            </>
          )}

          {(finished || session.status === 'in_progress') && (
            <div className="row-between" style={{ marginTop: 12 }}>
              <span className="muted">可随时结束并生成复盘</span>
              <button
                type="button"
                disabled={finishMut.isPending || session.status === 'finished'}
                onClick={() => finishMut.mutate()}
              >
                {session.status === 'finished' ? '已结束' : finishMut.isPending ? '生成中…' : '结束并复盘'}
              </button>
            </div>
          )}

          {session.summary && session.status === 'finished' && (
            <div className="gap-detail" style={{ marginTop: 16 }}>
              <h3>复盘 · 总分 {session.summary.overall ?? '—'}</h3>
              <p className="muted">
                维度：
                {Object.entries(session.summary.by_dimension || {})
                  .map(([k, v]) => `${k}=${v}`)
                  .join(' · ') || '—'}
              </p>
              <p>弱项轨道：{(session.summary.weak_tracks || []).join('、') || '—'}</p>
              <ul className="issue-list">
                {(session.summary.highlights || []).map((h) => (
                  <li key={h} style={{ gridTemplateColumns: '1fr' }}>
                    {h}
                  </li>
                ))}
                {(session.summary.actions || []).map((a) => (
                  <li key={a} style={{ gridTemplateColumns: '1fr' }}>
                    行动：{a}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <h3 style={{ marginTop: 18 }}>本题记录</h3>
          <ul className="issue-list">
            {(session.rounds || [])
              .filter((r) => r.a)
              .map((r) => (
                <li key={r.index} style={{ gridTemplateColumns: '70px 1fr' }}>
                  <span className="sev medium">#{r.index}</span>
                  <div>
                    <strong>[{r.track}]</strong> {r.q}
                    <div className="muted">答：{(r.a || '').slice(0, 120)}</div>
                    {r.scores && (
                      <div className="muted">
                        分：{r.scores.accuracy}/{r.scores.structure}/{r.scores.depth}/
                        {r.scores.expression} · {r.advice}
                      </div>
                    )}
                  </div>
                </li>
              ))}
          </ul>
        </section>
      )}

      <section className="panel">
        <div className="row-between">
          <h2>历史面试</h2>
          {(history.data?.length || 0) > 0 ? (
            <button
              type="button"
              className="resume-nav-btn ghost"
              disabled={clearAllMut.isPending}
              onClick={() => {
                if (window.confirm('确认清空全部历史面试？')) clearAllMut.mutate()
              }}
            >
              {clearAllMut.isPending ? '清空中…' : '清空全部'}
            </button>
          ) : null}
        </div>
        {!history.data?.length ? (
          <p className="muted">暂无记录。</p>
        ) : (
          <ul className="match-recent-list" style={{ marginTop: 10 }}>
            {(history.data || []).map((item) => {
              const diffLabel =
                item.difficulty === 'easy' ? '简单' : item.difficulty === 'hard' ? '困难' : '中等'
              const statusLabel = item.status === 'finished' ? '已结束' : '进行中'
              const score =
                item.overall != null && item.overall !== undefined ? `综合 ${item.overall}` : '未评分'
              return (
                <li key={item.interview_id} className="interview-hist-row">
                  <button
                    type="button"
                    className="match-hist-btn"
                    onClick={async () => {
                      const detail = await api<InterviewSession>(
                        `/api/interview/${item.interview_id}`,
                      )
                      setSession(detail)
                    }}
                  >
                    <span className="match-hist-line1">
                      <strong>
                        {diffLabel} · {statusLabel}
                      </strong>
                      <em>
                        已答 {item.answered}/{item.total}
                      </em>
                    </span>
                    <span className="match-hist-line2">
                      {score}
                      {item.created_at ? ` · ${new Date(item.created_at).toLocaleString()}` : ''}
                    </span>
                  </button>
                  <button
                    type="button"
                    className="resume-nav-btn ghost interview-hist-del"
                    disabled={deleteMut.isPending}
                    title="删除此记录"
                    onClick={(e) => {
                      e.stopPropagation()
                      if (window.confirm('确认删除这条面试记录？')) {
                        deleteMut.mutate(item.interview_id)
                      }
                    }}
                  >
                    删除
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </section>
    </ModuleConsole>
  )
}
