import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, getToken } from '../api/client'
import type { ResumeDetail, ResumeListItem, UploadResponse } from '../types'

export function ResumePage() {
  const qc = useQueryClient()
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [chatInput, setChatInput] = useState('请诊断我的简历')
  const [chatLog, setChatLog] = useState<string[]>([])
  const [trace, setTrace] = useState<string[]>([])
  const [streaming, setStreaming] = useState(false)

  const list = useQuery({
    queryKey: ['resumes'],
    queryFn: () => api<ResumeListItem[]>('/api/resume'),
  })

  const activeId = selectedId || list.data?.[0]?.resume_id || null

  const detail = useQuery({
    queryKey: ['resume', activeId],
    enabled: !!activeId,
    queryFn: () => api<ResumeDetail>(`/api/resume/${activeId}`),
  })

  const upload = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData()
      fd.append('file', file)
      return api<UploadResponse>('/api/resume/upload', { method: 'POST', body: fd })
    },
    onSuccess: (data) => {
      setSelectedId(data.resume_id)
      qc.invalidateQueries({ queryKey: ['resumes'] })
      qc.invalidateQueries({ queryKey: ['resume'] })
    },
  })

  const rediagnose = useMutation({
    mutationFn: async () => {
      if (!activeId) throw new Error('无简历')
      return api(`/api/resume/${activeId}/diagnose`, { method: 'POST' })
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['resume', activeId] })
      qc.invalidateQueries({ queryKey: ['resumes'] })
    },
  })

  const issues = detail.data?.diagnosis?.issues || []
  const warnings = (detail.data?.parsed?.parse_warnings as string[] | undefined) || []
  const parsedPreview = useMemo(() => {
    if (!detail.data?.parsed) return null
    const p = detail.data.parsed
    return {
      name: p.name,
      skills: p.skills,
      experiences: p.experiences,
      projects: p.projects,
      educations: p.educations,
    }
  }, [detail.data])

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
        body: JSON.stringify({ query: chatInput, resume_id: activeId }),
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
            if (event === 'degraded') setTrace((t) => [...t, `降级: ${payload.reason}`])
            if (event === 'done' && payload.answer) answer = payload.answer
          } catch {
            /* ignore partial */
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
    <div className="page resume-page">
      <header className="topbar">
        <Link to="/">← 工作台</Link>
        <strong>简历分析</strong>
      </header>

      <section className="panel">
        <h2>上传</h2>
        <input
          type="file"
          accept=".pdf,.docx,.doc"
          onChange={(e) => {
            const f = e.target.files?.[0]
            if (f) upload.mutate(f)
          }}
        />
        {upload.isPending && <p className="muted">解析中…</p>}
        {upload.isError && <p className="error">{(upload.error as Error).message}</p>}
      </section>

      <section className="panel">
        <h2>版本</h2>
        {!list.data?.length && <p className="muted">暂无简历，请先上传。</p>}
        <div className="version-row">
          {list.data?.map((r) => (
            <button
              key={r.resume_id}
              className={r.resume_id === activeId ? 'active' : ''}
              onClick={() => setSelectedId(r.resume_id)}
              type="button"
            >
              v{r.version} · 问题 {r.issue_count}
            </button>
          ))}
        </div>
      </section>

      {detail.data && (
        <>
          <section className="panel">
            <div className="row-between">
              <h2>结构化预览</h2>
              <button type="button" onClick={() => rediagnose.mutate()} disabled={rediagnose.isPending}>
                重新诊断
              </button>
            </div>
            {warnings.length > 0 && (
              <div className="warn">
                {warnings.map((w) => (
                  <div key={w}>{w}</div>
                ))}
              </div>
            )}
            <pre className="code-block">{JSON.stringify(parsedPreview, null, 2)}</pre>
          </section>

          <section className="panel">
            <h2>问题清单（{issues.length}）</h2>
            <ul className="issue-list">
              {issues.map((issue, idx) => (
                <li key={`${issue.section}-${issue.item}-${idx}`}>
                  <span className={`sev ${issue.severity}`}>{issue.severity}</span>
                  <strong>{issue.type}</strong>
                  <span>{issue.detail}</span>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}

      <section className="panel chat-panel">
        <h2>诊断对话（LangGraph）</h2>
        <div className="chat-log">
          {chatLog.map((line, i) => (
            <div key={i}>{line}</div>
          ))}
        </div>
        <div className="trace">{trace.join('  ')}</div>
        <div className="composer">
          <input value={chatInput} onChange={(e) => setChatInput(e.target.value)} />
          <button type="button" onClick={runChat} disabled={streaming || !activeId}>
            {streaming ? '运行中…' : '发送'}
          </button>
        </div>
      </section>
    </div>
  )
}
