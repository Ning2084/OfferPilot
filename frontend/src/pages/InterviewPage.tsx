import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, getToken } from '../api/client'
import type { ResumeListItem } from '../types'

type JdListItem = {
  jd_id: string
  title?: string | null
  stack_count: number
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

export function InterviewPage() {
  const qc = useQueryClient()
  const [resumeId, setResumeId] = useState('')
  const [jdId, setJdId] = useState('')
  const [difficulty, setDifficulty] = useState('medium')
  const [session, setSession] = useState<InterviewSession | null>(null)
  const [answer, setAnswer] = useState('')
  const [chatInput, setChatInput] = useState('开始模拟面试，按我的简历和 JD 出题')
  const [chatLog, setChatLog] = useState<string[]>([])
  const [trace, setTrace] = useState<string[]>([])
  const [streaming, setStreaming] = useState(false)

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

  const activeResumeId = resumeId || resumes.data?.[0]?.resume_id || ''
  const activeJdId = jdId || jds.data?.[0]?.jd_id || ''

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

  async function runChat() {
    setStreaming(true)
    setTrace([])
    setChatLog((prev) => [...prev, `你：${chatInput}`])
    try {
      const res = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${getToken()}`,
        },
        body: JSON.stringify({
          query: chatInput,
          resume_id: activeResumeId || null,
          jd_id: activeJdId || null,
        }),
      })
      if (!res.ok || !res.body) throw new Error('对话失败')
      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      let reply = ''
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const chunks = buffer.split('\n\n')
        buffer = chunks.pop() || ''
        for (const chunk of chunks) {
          const lines = chunk.split('\n')
          let event = 'message'
          let data = ''
          for (const line of lines) {
            if (line.startsWith('event:')) event = line.slice(6).trim()
            if (line.startsWith('data:')) data += line.slice(5).trim()
          }
          if (!data) continue
          try {
            const payload = JSON.parse(data)
            if (event === 'node_start') setTrace((t) => [...t, `→ ${payload.node}`])
            if (event === 'token') reply += payload.text || ''
            if (event === 'done' && payload.answer) reply = payload.answer
          } catch {
            /* ignore */
          }
        }
      }
      setChatLog((prev) => [...prev, `Agent：${reply || '（无内容）'}`])
    } catch (err) {
      setChatLog((prev) => [...prev, `错误：${err instanceof Error ? err.message : '失败'}`])
    } finally {
      setStreaming(false)
    }
  }

  const finished = session?.status === 'finished' || session?.phase === 'finished_questions'
  const prompt = session?.awaiting_followup ? session.followup : session?.question

  return (
    <div className="page">
      <header className="topbar">
        <Link to="/">← 工作台</Link>
        <strong>模拟面试</strong>
      </header>

      {!resumes.data?.length && (
        <div className="warn">
          尚未上传简历。请先前往 <Link to="/resume">简历分析</Link>。
        </div>
      )}
      {!jds.data?.length && (
        <div className="warn">
          尚未保存 JD。请先前往 <Link to="/jd">JD 匹配</Link>。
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
                  v{r.version} {r.name || ''}
                </option>
              ))}
            </select>
          </label>
          <label>
            JD
            <select value={activeJdId} onChange={(e) => setJdId(e.target.value)}>
              {(jds.data || []).map((j) => (
                <option key={j.jd_id} value={j.jd_id}>
                  {(j.title || 'JD').slice(0, 24)} · 栈{j.stack_count}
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
          <span className="muted">规则题库 + 四维评分（无 LLM 可跑）</span>
          <button
            type="button"
            disabled={startMut.isPending || !activeResumeId || !activeJdId}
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
        <h2>历史面试</h2>
        {!history.data?.length && <p className="muted">暂无记录。</p>}
        <div className="version-row">
          {(history.data || []).map((item) => (
            <button
              key={item.interview_id}
              type="button"
              onClick={async () => {
                const detail = await api<InterviewSession>(`/api/interview/${item.interview_id}`)
                setSession(detail)
              }}
            >
              {item.difficulty} · {item.status} · {item.answered}/{item.total}
              {item.overall != null ? ` · ${item.overall}` : ''}
            </button>
          ))}
        </div>
      </section>

      <section className="panel chat-panel">
        <h2>面试对话（LangGraph / mock_interview）</h2>
        <div className="chat-log">
          {chatLog.map((line, i) => (
            <div key={i}>{line}</div>
          ))}
        </div>
        <div className="trace">{trace.join('  ')}</div>
        <div className="composer">
          <input value={chatInput} onChange={(e) => setChatInput(e.target.value)} />
          <button
            type="button"
            onClick={runChat}
            disabled={streaming || !activeResumeId}
          >
            {streaming ? '运行中…' : '发送'}
          </button>
        </div>
      </section>
    </div>
  )
}
