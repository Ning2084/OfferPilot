import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { displayJobTitle } from '../lib/jobTitle'
import { getSelectedJdId, setSelectedJdId } from '../lib/sessionContext'
import { useWorkspace } from '../lib/useWorkspace'

type JdListItem = {
  jd_id: string
  title?: string | null
  match_score?: number | null
}

type JobQuestion = {
  index: number
  track: string
  q: string
  standard_answer?: string
  keywords?: string[]
}

type GenQuestionsResult = {
  jd_id: string
  role?: string | null
  questions: JobQuestion[]
  total: number
}

const TRACK_LABEL: Record<string, string> = {
  tech: '技术',
  project: '项目',
  behavior: '行为',
}

export function JdQuestionsPage() {
  const [params] = useSearchParams()
  const [jdId, setJdId] = useState('')
  const [questions, setQuestions] = useState<JobQuestion[]>([])
  const [cursor, setCursor] = useState(0)
  const [draft, setDraft] = useState('')
  const [revealed, setRevealed] = useState(false)
  const [userAnswers, setUserAnswers] = useState<Record<number, string>>({})

  const workspace = useWorkspace()
  const jds = useQuery({
    queryKey: ['jds'],
    queryFn: () => api<JdListItem[]>('/api/jd'),
  })

  useEffect(() => {
    const qJd = params.get('jd_id') || ''
    if (qJd) {
      setJdId(qJd)
      setSelectedJdId(qJd)
    }
  }, [params])

  const matchReady = !!workspace.data?.gates.has_match
  const matchJdId = getSelectedJdId() || workspace.data?.jobs?.[0]?.jd_id || ''
  const activeJdId = jdId || matchJdId || ''
  const jobOptions = workspace.data?.jobs?.length
    ? workspace.data.jobs.map((j) => ({
        jd_id: j.jd_id,
        title: j.title,
        match_score: j.match_score,
      }))
    : jds.data || []

  const current = questions[cursor] || null

  const genMut = useMutation({
    mutationFn: () =>
      api<GenQuestionsResult>('/api/jd/gen-questions', {
        method: 'POST',
        body: JSON.stringify({
          jd_id: activeJdId,
          difficulty: 'medium',
          n: 4,
        }),
      }),
    onSuccess: (data) => {
      setQuestions(data.questions || [])
      setCursor(0)
      setDraft('')
      setRevealed(false)
      setUserAnswers({})
    },
  })

  function onReveal() {
    if (!current || !draft.trim()) return
    setUserAnswers((prev) => ({ ...prev, [current.index]: draft.trim() }))
    setRevealed(true)
  }

  function onNext() {
    if (cursor >= questions.length - 1) return
    const next = cursor + 1
    setCursor(next)
    setDraft(userAnswers[questions[next]?.index] || '')
    setRevealed(!!userAnswers[questions[next]?.index])
  }

  function onPrev() {
    if (cursor <= 0) return
    const prev = cursor - 1
    setCursor(prev)
    setDraft(userAnswers[questions[prev]?.index] || '')
    setRevealed(!!userAnswers[questions[prev]?.index])
  }

  return (
    <div className="page module-page job-questions-page flex flex-col gap-4">
      <div className="page-head">
        <div>
          <h1 className="tracking-tight">岗位出题</h1>
          <p className="text-[var(--ink-soft)]">
            检索岗位题目，作答后对照标准答案。返回 <Link to="/jd">岗位匹配</Link>
          </p>
        </div>
      </div>

      {!matchReady && (
        <div className="warn">
          请先完成 <Link to="/jd">岗位匹配</Link>。
        </div>
      )}

      <section className="panel job-q-toolbar">
        <div className="gap-controls">
          <label>
            岗位
            <select
              value={activeJdId}
              onChange={(e) => {
                setJdId(e.target.value)
                setSelectedJdId(e.target.value || null)
                setQuestions([])
                setCursor(0)
                setDraft('')
                setRevealed(false)
              }}
            >
              {!activeJdId && <option value="">请选择岗位</option>}
              {jobOptions.map((j) => (
                <option key={j.jd_id} value={j.jd_id}>
                  {displayJobTitle(j.title)}
                  {j.match_score != null ? ` · ${j.match_score}分` : ''}
                </option>
              ))}
            </select>
          </label>
        </div>
        <button
          type="button"
          className="resume-nav-btn solid"
          disabled={genMut.isPending || !matchReady || !activeJdId}
          onClick={() => genMut.mutate()}
        >
          {genMut.isPending ? '检索中…' : questions.length ? '重新出题' : '检索出题'}
        </button>
        {genMut.isError && <p className="error">{(genMut.error as Error).message}</p>}
      </section>

      {current && (
        <section className="panel job-q-practice">
          <div className="row-between job-q-meta">
            <span className="pill">
              {TRACK_LABEL[current.track] || current.track} · {cursor + 1}/{questions.length}
            </span>
          </div>
          <h2 className="job-q-prompt">{current.q}</h2>

          <label className="job-q-input-label">
            你的作答
            <textarea
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              rows={5}
              placeholder="在此输入你的回答…"
              disabled={revealed}
            />
          </label>

          <div className="job-q-actions">
            <button type="button" className="resume-nav-btn ghost" disabled={cursor <= 0} onClick={onPrev}>
              上一题
            </button>
            {!revealed ? (
              <button
                type="button"
                className="resume-nav-btn solid"
                disabled={!draft.trim()}
                onClick={onReveal}
              >
                查看标准答案
              </button>
            ) : (
              <button
                type="button"
                className="resume-nav-btn solid"
                disabled={cursor >= questions.length - 1}
                onClick={onNext}
              >
                {cursor >= questions.length - 1 ? '已完成' : '下一题'}
              </button>
            )}
          </div>

          {revealed && (
            <div className="job-q-standard">
              <h3>标准答案</h3>
              <p>{current.standard_answer || '暂无标准答案。'}</p>
            </div>
          )}
        </section>
      )}

      {!current && !genMut.isPending && matchReady && (
        <p className="muted">选择岗位后点击「检索出题」开始练习。</p>
      )}
    </div>
  )
}
