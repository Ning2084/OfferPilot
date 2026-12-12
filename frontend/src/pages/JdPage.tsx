import { useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, getToken } from '../api/client'
import type { ResumeListItem } from '../types'

type JdListItem = {
  jd_id: string
  title?: string | null
  company?: string | null
  created_at: string
  low_confidence: boolean
  stack_count: number
}

type MatchResponse = {
  jd_id?: string | null
  resume_id: string
  parsed: {
    must?: string[]
    plus?: string[]
    implicit?: string[]
    stack?: string[]
    years?: number | null
    low_confidence?: boolean
    warnings?: string[]
  }
  match: {
    score: number
    breakdown: Record<string, number>
    gaps: { type: string; item: string; detail: string }[]
  }
}

const SAMPLE_JD = `岗位：后端工程师（Python）
任职要求：
1. 熟悉 Python / FastAPI，有 2-4 年后端经验
2. 熟悉 PostgreSQL、Redis
3. 了解 Docker 与基础 Linux
加分项：有 LangGraph / Agent 项目经验
能承受一定压力，具备良好沟通协作能力`

export function JdPage() {
  const qc = useQueryClient()
  const [rawText, setRawText] = useState(SAMPLE_JD)
  const [resumeId, setResumeId] = useState<string>('')
  const [result, setResult] = useState<MatchResponse | null>(null)
  const [chatInput, setChatInput] = useState('帮我看看这份 JD 是否适合我')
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

  const activeResumeId = resumeId || resumes.data?.[0]?.resume_id || ''

  const matchMut = useMutation({
    mutationFn: async () =>
      api<MatchResponse>('/api/jd/match', {
        method: 'POST',
        body: JSON.stringify({
          raw_text: rawText,
          resume_id: activeResumeId || null,
          title: '粘贴 JD',
        }),
      }),
    onSuccess: (data) => {
      setResult(data)
      qc.invalidateQueries({ queryKey: ['jds'] })
      qc.invalidateQueries({ queryKey: ['profile'] })
    },
  })

  const gaps = result?.match?.gaps || []
  const parsed = result?.parsed

  const scoreLabel = useMemo(() => {
    const s = result?.match?.score
    if (s == null) return ''
    if (s >= 80) return '较高匹配'
    if (s >= 60) return '中等匹配'
    return '偏低，建议补齐差距'
  }, [result])

  async function onMatch(e: FormEvent) {
    e.preventDefault()
    if (!activeResumeId) return
    matchMut.mutate()
  }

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
          jd_id: result?.jd_id || null,
          jd_text: rawText,
        }),
      })
      if (!res.ok || !res.body) throw new Error('对话失败')
      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      let answer = ''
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
            if (event === 'token') answer += payload.text || ''
            if (event === 'done' && payload.answer) answer = payload.answer
          } catch {
            /* ignore */
          }
        }
      }
      setChatLog((prev) => [...prev, `Agent：${answer || '（无内容）'}`])
    } catch (err) {
      setChatLog((prev) => [...prev, `错误：${err instanceof Error ? err.message : '失败'}`])
    } finally {
      setStreaming(false)
    }
  }

  return (
    <div className="page">
      <header className="topbar">
        <Link to="/">← 工作台</Link>
        <strong>JD 匹配</strong>
      </header>

      {!resumes.data?.length && (
        <div className="warn">
          尚未上传简历。请先前往 <Link to="/resume">简历分析</Link> 上传后再匹配。
        </div>
      )}

      <form className="panel" onSubmit={onMatch}>
        <h2>粘贴 JD</h2>
        <label className="muted">选择简历版本</label>
        <select
          value={activeResumeId}
          onChange={(e) => setResumeId(e.target.value)}
          style={{ width: '100%', marginBottom: 10, padding: 8, borderRadius: 8 }}
        >
          {(resumes.data || []).map((r) => (
            <option key={r.resume_id} value={r.resume_id}>
              v{r.version} {r.name || ''} · 问题 {r.issue_count}
            </option>
          ))}
        </select>
        <textarea
          value={rawText}
          onChange={(e) => setRawText(e.target.value)}
          rows={12}
          style={{ width: '100%', padding: 12, borderRadius: 10, border: '1px solid var(--line)' }}
        />
        <div className="row-between" style={{ marginTop: 12 }}>
          <span className="muted">规则解析 + 可解释打分（无 LLM 可跑）</span>
          <button type="submit" disabled={matchMut.isPending || !activeResumeId}>
            {matchMut.isPending ? '匹配中…' : '解析并匹配'}
          </button>
        </div>
        {matchMut.isError && <p className="error">{(matchMut.error as Error).message}</p>}
      </form>

      {result && (
        <>
          <section className="panel">
            <h2>
              匹配分 {result.match.score}{' '}
              <span className="pill">{scoreLabel}</span>
            </h2>
            <p className="muted">
              breakdown: skill={result.match.breakdown.skill} · years=
              {result.match.breakdown.years} · keyword={result.match.breakdown.keyword}
            </p>
            {(parsed?.warnings || []).length > 0 && (
              <div className="warn">
                {(parsed?.warnings || []).map((w) => (
                  <div key={w}>{w}</div>
                ))}
              </div>
            )}
            <pre className="code-block">
              {JSON.stringify(
                {
                  must: parsed?.must,
                  plus: parsed?.plus,
                  implicit: parsed?.implicit,
                  stack: parsed?.stack,
                  years: parsed?.years,
                },
                null,
                2,
              )}
            </pre>
          </section>

          <section className="panel">
            <h2>差距项（{gaps.length}）</h2>
            <ul className="issue-list">
              {gaps.map((g, idx) => (
                <li key={`${g.type}-${g.item}-${idx}`}>
                  <span className="sev medium">{g.type}</span>
                  <strong>{g.item}</strong>
                  <span>{g.detail}</span>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}

      <section className="panel">
        <h2>历史 JD</h2>
        {!jds.data?.length && <p className="muted">暂无保存记录。</p>}
        <div className="version-row">
          {(jds.data || []).map((j) => (
            <button
              key={j.jd_id}
              type="button"
              onClick={async () => {
                const detail = await api<{ raw_text: string; jd_id: string }>(`/api/jd/${j.jd_id}`)
                setRawText(detail.raw_text)
              }}
            >
              {(j.title || 'JD').slice(0, 12)} · 栈{j.stack_count}
            </button>
          ))}
        </div>
      </section>

      <section className="panel chat-panel">
        <h2>匹配对话（LangGraph / jd_analyze）</h2>
        <div className="chat-log">
          {chatLog.map((line, i) => (
            <div key={i}>{line}</div>
          ))}
        </div>
        <div className="trace">{trace.join('  ')}</div>
        <div className="composer">
          <input value={chatInput} onChange={(e) => setChatInput(e.target.value)} />
          <button type="button" onClick={runChat} disabled={streaming || !rawText.trim()}>
            {streaming ? '运行中…' : '发送'}
          </button>
        </div>
      </section>
    </div>
  )
}
