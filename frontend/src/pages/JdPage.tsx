import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { displayJobTitle } from '../lib/jobTitle'
import { resumeDisplayName } from '../lib/resumeLabel'
import {
  getActiveResumeId,
  setActiveResumeId,
  setSelectedJdId,
  type MatchPayload as CtxMatch,
} from '../lib/sessionContext'
import { useWorkspace } from '../lib/useWorkspace'
import type { ResumeListItem } from '../types'

const GAP_TYPE_LABEL: Record<string, string> = {
  missing_must: '必备缺失',
  missing_stack: '技术栈缺失',
  weak_coverage: '覆盖偏弱',
  years_gap: '年限差距',
  keyword_gap: '关键词缺口',
}

type MatchPayload = CtxMatch & {
  parsed: {
    must?: string[]
    plus?: string[]
    implicit?: string[]
    stack?: string[]
    years?: number | null
    warnings?: string[]
  }
}

type SuggestResponse = {
  resume_id: string
  suggestions: MatchPayload[]
}

type JdListItem = {
  jd_id: string
  title?: string | null
  company?: string | null
  created_at: string
  match_score?: number | null
  matched_resume_id?: string | null
  gap_count?: number
  stack_count: number
}

type JdDetail = {
  jd_id: string
  title?: string | null
  raw_text: string
  parsed: Record<string, unknown> & {
    _match?: {
      resume_id?: string
      score?: number
      breakdown?: Record<string, number>
      gaps?: { type: string; item: string; detail: string }[]
    }
    _matched_resume_id?: string
  }
  created_at: string
}

type Mode = 'resume' | 'paste' | 'results'

const SAMPLE_TITLE = '后端工程师(Python)'
const SAMPLE_REQ = `任职要求：
1. 熟悉 Python / FastAPI，有 2-4 年后端经验
2. 熟悉 PostgreSQL、Redis
3. 了解 Docker 与基础 Linux
加分项：有高并发或分布式项目经验`

function jobTitle(j: { title?: string | null }) {
  return displayJobTitle(j.title)
}

function visibleWarnings(warnings?: string[]) {
  return (warnings || []).filter((w) => !/DeepSeek|deepseek/i.test(w))
}

function detailToMatch(d: JdDetail, resumeId: string): MatchPayload {
  const snap = d.parsed?._match || {}
  const publicParsed = { ...d.parsed }
  delete publicParsed._match
  delete publicParsed._matched_resume_id
  return {
    jd_id: d.jd_id,
    resume_id: String(snap.resume_id || resumeId),
    title: d.title,
    parsed: publicParsed as MatchPayload['parsed'],
    match: {
      score: Number(snap.score ?? 0),
      breakdown: (snap.breakdown || {}) as Record<string, number>,
      gaps: snap.gaps || [],
    },
  }
}

function TagBlock({ title, items }: { title: string; items?: string[] | null }) {
  const list = (items || []).map((x) => String(x).trim()).filter(Boolean)
  if (!list.length) return null
  return (
    <div className="match-tag-block">
      <h4 className="struct-label">{title}</h4>
      <div className="match-tag-flow">
        {list.map((x) => (
          <span key={x}>{x}</span>
        ))}
      </div>
    </div>
  )
}

function MatchResultPanel({
  result,
  onJobQuestions,
}: {
  result: MatchPayload
  onJobQuestions: () => void
}) {
  const gaps = result.match?.gaps || []
  const parsed = result.parsed
  const warns = visibleWarnings(parsed?.warnings)
  const s = result.match?.score
  const scoreLabel =
    s == null ? '' : s >= 80 ? '较高匹配' : s >= 60 ? '中等匹配' : '偏低，建议补齐差距'

  return (
    <>
      <section className="panel">
        <div className="row-between">
          <h2>
            {jobTitle(result)} · 匹配分 {result.match.score}{' '}
            <span className="pill">{scoreLabel}</span>
          </h2>
          <button type="button" className="resume-nav-btn solid" onClick={onJobQuestions}>
            岗位出题
          </button>
        </div>
        <div className="salary-band" style={{ marginTop: 12 }}>
          <div className="salary-cell">
            <span className="muted">技能覆盖</span>
            <strong>{result.match.breakdown.skill ?? '—'}</strong>
          </div>
          <div className="salary-cell">
            <span className="muted">年限匹配</span>
            <strong>{result.match.breakdown.years ?? '—'}</strong>
          </div>
          <div className="salary-cell">
            <span className="muted">关键词</span>
            <strong>{result.match.breakdown.keyword ?? '—'}</strong>
          </div>
        </div>
        {warns.length > 0 && (
          <div className="warn">
            {warns.map((w) => (
              <div key={w}>{w}</div>
            ))}
          </div>
        )}
        <div className="match-tag-grid">
          <TagBlock title="必备要求" items={parsed?.must} />
          <TagBlock title="技术栈" items={parsed?.stack} />
          <TagBlock title="加分项" items={parsed?.plus} />
          <TagBlock title="隐含要求" items={parsed?.implicit} />
        </div>
        {parsed?.years != null ? (
          <p className="muted" style={{ marginTop: 8 }}>
            期望年限约 {parsed.years} 年
          </p>
        ) : null}
      </section>

      <section className="panel">
        <h2>差距项（{gaps.length}）</h2>
        {gaps.length === 0 ? (
          <p className="muted">暂无明显差距项。</p>
        ) : (
          <ul className="issue-list">
            {gaps.map((g, idx) => (
              <li key={`${g.type}-${g.item}-${idx}`} className="issue-item">
                <div className="issue-meta">
                  <span className="sev medium">{GAP_TYPE_LABEL[g.type] || g.type}</span>
                  <strong className="issue-type">{g.item}</strong>
                </div>
                <p className="issue-detail">{g.detail}</p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  )
}

export function JdPage() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const workspace = useWorkspace()
  const [mode, setMode] = useState<Mode>('resume')
  const [resumeId, setResumeId] = useState(() => getActiveResumeId() || '')
  const [jobTitleInput, setJobTitleInput] = useState(SAMPLE_TITLE)
  const [requirements, setRequirements] = useState(SAMPLE_REQ)
  const [result, setResult] = useState<MatchPayload | null>(null)
  const [suggestions, setSuggestions] = useState<MatchPayload[]>([])
  const [activeSuggestIdx, setActiveSuggestIdx] = useState(0)

  const resumes = useQuery({
    queryKey: ['resumes'],
    queryFn: () => api<ResumeListItem[]>('/api/resume'),
  })
  const jds = useQuery({
    queryKey: ['jds'],
    queryFn: () => api<JdListItem[]>('/api/jd'),
  })

  const hasResume = !!workspace.data?.gates.has_resume
  const wsResumeId = workspace.data?.resume?.resume_id || ''
  const activeResumeId = resumeId || wsResumeId || getActiveResumeId() || ''
  const activeResume = (resumes.data || []).find((r) => r.resume_id === activeResumeId)
  const activeLabel = activeResume
    ? resumeDisplayName(activeResume)
    : workspace.data?.resume?.label || ''

  const jobRecords = useMemo(() => {
    const list = jds.data || []
    if (!activeResumeId) return list
    const tied = list.filter(
      (j) => !j.matched_resume_id || String(j.matched_resume_id) === activeResumeId,
    )
    return tied.length ? tied : list
  }, [jds.data, activeResumeId])

  const displayResult = useMemo(() => {
    if (mode !== 'results') return null
    if (suggestions.length) return suggestions[activeSuggestIdx] || suggestions[0]
    return result
  }, [mode, suggestions, activeSuggestIdx, result])

  function applySuggestions(list: MatchPayload[], rid: string) {
    setSuggestions(list)
    setActiveSuggestIdx(0)
    setResult(list[0] || null)
    setActiveResumeId(rid)
    if (list[0]?.jd_id) setSelectedJdId(String(list[0].jd_id))
    setMode('results')
    qc.invalidateQueries({ queryKey: ['jds'] })
    qc.invalidateQueries({ queryKey: ['workspace'] })
    qc.invalidateQueries({ queryKey: ['profile'] })
  }

  const suggestMut = useMutation({
    mutationFn: async (rid: string) =>
      api<SuggestResponse>('/api/jd/suggest-match', {
        method: 'POST',
        body: JSON.stringify({ resume_id: rid }),
      }),
    onSuccess: (data, rid) => {
      applySuggestions((data.suggestions || []) as MatchPayload[], rid)
    },
  })

  const matchMut = useMutation({
    mutationFn: async (body: { resume_id: string; raw_text?: string; title?: string; jd_id?: string }) =>
      api<MatchPayload>('/api/jd/match', {
        method: 'POST',
        body: JSON.stringify(body),
      }),
    onSuccess: (data, vars) => {
      applySuggestions([data], vars.resume_id)
    },
  })

  const openJobMut = useMutation({
    mutationFn: async (jdId: string) => api<JdDetail>(`/api/jd/${jdId}`),
    onSuccess: (data) => {
      const rid = activeResumeId || wsResumeId
      const m = detailToMatch(data, rid)
      setSuggestions([m])
      setActiveSuggestIdx(0)
      setResult(m)
      setSelectedJdId(data.jd_id)
      setMode('results')
    },
  })

  const clearJobsMut = useMutation({
    mutationFn: () => api<{ deleted_count?: number }>('/api/jd', { method: 'DELETE' }),
    onSuccess: () => {
      setSuggestions([])
      setResult(null)
      setSelectedJdId(null)
      setMode('resume')
      qc.invalidateQueries({ queryKey: ['jds'] })
      qc.invalidateQueries({ queryKey: ['workspace'] })
    },
  })

  function onSuggest(e: FormEvent) {
    e.preventDefault()
    if (!hasResume || !activeResumeId) return
    suggestMut.mutate(activeResumeId)
  }

  function onPasteMatch(e: FormEvent) {
    e.preventDefault()
    if (!hasResume || !activeResumeId || !requirements.trim()) return
    const title = jobTitleInput.trim() || '未命名岗位'
    matchMut.mutate({
      resume_id: activeResumeId,
      title,
      raw_text: `岗位：${title}\n${requirements.trim()}`,
    })
  }

  function onRematch() {
    if (!activeResumeId || !hasResume) return
    if (suggestions.length === 1 && suggestions[0]?.jd_id) {
      matchMut.mutate({ resume_id: activeResumeId, jd_id: String(suggestions[0].jd_id) })
      return
    }
    suggestMut.mutate(activeResumeId)
  }

  const pending = suggestMut.isPending || matchMut.isPending || openJobMut.isPending
  const gateOk = hasResume && !!activeResumeId

  function goJobQuestions(match?: MatchPayload | null) {
    const src = match || displayResult
    const q = new URLSearchParams()
    const rid = String(src?.resume_id || activeResumeId || '')
    const jid = String(src?.jd_id || '')
    if (rid) q.set('resume_id', rid)
    if (jid) q.set('jd_id', jid)
    if (jid) setSelectedJdId(jid)
    navigate(`/jd/questions?${q.toString()}`)
  }

  return (
    <div className="page module-page">
      <div className="page-head">
        <div>
          <h1>岗位匹配</h1>
        </div>
      </div>

      {!hasResume && (
        <div className="warn">
          尚未完成简历分析。请先前往 <Link to="/resume">简历分析</Link> 上传并解析简历。
        </div>
      )}

      <div className="resume-nav match-seg" role="tablist" aria-label="匹配方式">
        <button
          type="button"
          className={`resume-nav-btn${mode === 'resume' ? ' active' : ''}`}
          onClick={() => setMode('resume')}
        >
          简历匹配
        </button>
        <button
          type="button"
          className={`resume-nav-btn${mode === 'paste' ? ' active' : ''}`}
          onClick={() => setMode('paste')}
        >
          粘贴匹配
        </button>
        <button
          type="button"
          className={`resume-nav-btn${mode === 'results' ? ' active' : ''}`}
          onClick={() => setMode('results')}
        >
          匹配结果
        </button>
      </div>

      {mode === 'resume' && (
        <section className="panel">
          <form className="match-toolbar match-toolbar-compact" onSubmit={onSuggest}>
            <label className="match-toolbar-field match-toolbar-resume">
              <span className="muted">简历</span>
              <select
                value={activeResumeId}
                onChange={(e) => {
                  setResumeId(e.target.value)
                  setActiveResumeId(e.target.value || null)
                }}
                disabled={!hasResume}
              >
                {!activeResumeId && <option value="">请先上传简历</option>}
                {(resumes.data || []).map((r) => (
                  <option key={r.resume_id} value={r.resume_id}>
                    {resumeDisplayName(r)}
                  </option>
                ))}
              </select>
            </label>
            <button type="submit" className="resume-nav-btn solid" disabled={pending || !gateOk}>
              {suggestMut.isPending ? '匹配中…' : '开始匹配'}
            </button>
          </form>
          {suggestMut.isError && <p className="error">{(suggestMut.error as Error).message}</p>}

          <div className="match-recent">
            <div className="row-between">
              <h3>当前匹配岗位</h3>
              {jobRecords.length > 0 ? (
                <button
                  type="button"
                  className="resume-nav-btn ghost"
                  disabled={clearJobsMut.isPending}
                  onClick={() => {
                    if (window.confirm('确认清空本账号全部岗位匹配记录？')) clearJobsMut.mutate()
                  }}
                >
                  {clearJobsMut.isPending ? '清空中…' : '删除记录'}
                </button>
              ) : null}
            </div>
            {!jobRecords.length ? (
              <p className="muted">暂无记录。完成匹配后可进入差距图谱。</p>
            ) : (
              <ul className="match-recent-list">
                {jobRecords.map((j) => (
                  <li key={j.jd_id}>
                    <button
                      type="button"
                      className="match-hist-btn"
                      onClick={() => openJobMut.mutate(j.jd_id)}
                    >
                      <span className="match-hist-line1">
                        <strong>{jobTitle(j)}</strong>
                        <em>
                          {j.match_score != null ? `${j.match_score} 分` : '已解析'}
                          {activeLabel ? ` · ${activeLabel}` : ''}
                        </em>
                      </span>
                      <span className="match-hist-line2">
                        岗位匹配 · 缺口 {j.gap_count ?? 0} ·{' '}
                        {j.created_at ? new Date(j.created_at).toLocaleString() : ''}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>
      )}

      {mode === 'paste' && (
        <form className="panel" onSubmit={onPasteMatch}>
          <div className="match-toolbar match-toolbar-compact" style={{ marginBottom: 14 }}>
            <label className="match-toolbar-field match-toolbar-resume">
              <span className="muted">简历</span>
              <select
                value={activeResumeId}
                onChange={(e) => {
                  setResumeId(e.target.value)
                  setActiveResumeId(e.target.value || null)
                }}
                disabled={!hasResume}
              >
                {!activeResumeId && <option value="">请先上传简历</option>}
                {(resumes.data || []).map((r) => (
                  <option key={r.resume_id} value={r.resume_id}>
                    {resumeDisplayName(r)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label className="muted">岗位名称</label>
          <input
            value={jobTitleInput}
            onChange={(e) => setJobTitleInput(e.target.value)}
            placeholder="例如：后端工程师(Python)"
            className="match-input"
          />
          <label className="muted">岗位要求</label>
          <textarea
            value={requirements}
            onChange={(e) => setRequirements(e.target.value)}
            rows={10}
            placeholder="粘贴任职要求、技术栈、年限等"
            className="match-textarea"
          />
          <div className="row-between" style={{ marginTop: 12 }}>
            <span className="muted">仅对照上方所选当前简历</span>
            <button
              type="submit"
              className="resume-nav-btn solid"
              disabled={pending || !gateOk || !requirements.trim()}
            >
              {matchMut.isPending ? '分析中…' : '分析匹配'}
            </button>
          </div>
          {matchMut.isError && <p className="error">{(matchMut.error as Error).message}</p>}
        </form>
      )}

      {mode === 'results' && (
        <>
          {!displayResult ? (
            <section className="panel">
              <p className="muted">
                暂无匹配结果。请先完成匹配，或从「当前匹配岗位」打开已有岗位。
              </p>
            </section>
          ) : (
            <>
              <section className="panel">
                <div className="row-between">
                  <h2>匹配结果</h2>
                  <div className="match-result-actions">
                    <button
                      type="button"
                      className="resume-nav-btn solid"
                      onClick={() => goJobQuestions(displayResult)}
                    >
                      岗位出题
                    </button>
                    <button
                      type="button"
                      className="resume-nav-btn solid"
                      disabled={pending || !gateOk}
                      onClick={onRematch}
                    >
                      {pending ? '匹配中…' : '重新匹配'}
                    </button>
                  </div>
                </div>
                {suggestions.length > 1 && (
                  <div className="version-row" style={{ marginTop: 10 }}>
                    {suggestions.map((s, idx) => (
                      <button
                        key={s.jd_id || `${s.title}-${idx}`}
                        type="button"
                        className={`resume-nav-btn${idx === activeSuggestIdx ? ' active' : ''}`}
                        onClick={() => {
                          setActiveSuggestIdx(idx)
                          setResult(s)
                          if (s.jd_id) setSelectedJdId(String(s.jd_id))
                        }}
                      >
                        {jobTitle(s)} · {s.match.score}分
                      </button>
                    ))}
                  </div>
                )}
              </section>
              <MatchResultPanel
                result={displayResult}
                onJobQuestions={() => goJobQuestions(displayResult)}
              />
            </>
          )}
        </>
      )}
    </div>
  )
}
