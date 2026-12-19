import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { resumeDisplayName } from '../lib/resumeLabel'
import { getActiveResumeId, setActiveResumeId } from '../lib/sessionContext'
import { streamChat } from '../api/streamChat'
import { InterruptCard } from '../components/InterruptCard'
import type { ChatBubble } from '../components/ModuleConsole'
import type { ResumeDetail, ResumeListItem, UploadResponse } from '../types'

type WorkspaceTab = 'upload' | 'preview' | 'issues' | 'chat' | 'rewrite'

type ExpItem = { company?: string | null; title?: string | null; bullets?: string[] }
type EduItem = { school?: string | null; degree?: string | null; major?: string | null }
type ProjItem = { name?: string | null; bullets?: string[] }

type ParsedPreview = {
  name?: string | null
  age?: number | null
  gender?: string | null
  phone?: string | null
  email?: string | null
  skills?: string[]
  educations?: EduItem[]
  awards?: string[]
  internships?: ExpItem[]
  experiences?: ExpItem[]
  projects?: ProjItem[]
}

const NAV: { id: WorkspaceTab; label: string }[] = [
  { id: 'upload', label: '上传简历' },
  { id: 'preview', label: '结构化预览' },
  { id: 'issues', label: '问题清单' },
  { id: 'chat', label: '会话诊断' },
  { id: 'rewrite', label: '生成改写' },
]

const SEV_LABEL: Record<string, string> = {
  high: '高',
  medium: '中',
  low: '低',
}

const ISSUE_TYPE_LABEL: Record<string, string> = {
  missing_experience: '缺少经历',
  no_metrics: '缺少量化',
  star_incomplete: 'STAR 不完整',
  verbose: '描述过长',
  keyword_gap: '关键词缺口',
}

const SECTION_LABEL: Record<string, string> = {
  experiences: '经历',
  internships: '实习',
  projects: '项目',
  skills: '技能',
  education: '教育',
  educations: '教育',
  awards: '奖项',
}

function formatEdu(e: EduItem) {
  return [e.school, e.degree, e.major].filter(Boolean).join(' · ') || '未识别学历'
}

function ExpList({ items, empty }: { items: ExpItem[]; empty: string }) {
  if (!items.length) return <p className="muted">{empty}</p>
  return (
    <>
      {items.map((e, i) => (
        <div key={i} className="struct-item">
          <strong>
            {e.company || '单位'}
            {e.title ? ` · ${e.title}` : ''}
          </strong>
          <ul>
            {(e.bullets || []).slice(0, 5).map((b, j) => (
              <li key={j}>{b}</li>
            ))}
          </ul>
        </div>
      ))}
    </>
  )
}

function StructPreview({ parsedPreview }: { parsedPreview: ParsedPreview | null }) {
  if (!parsedPreview) return <p className="muted">请先上传或选择简历版本。</p>
  const edus = parsedPreview.educations || []
  const awards = parsedPreview.awards || []
  const internships = parsedPreview.internships || []
  const experiences = parsedPreview.experiences || []
  const projects = parsedPreview.projects || []
  return (
    <div className="resume-struct">
      <div className="struct-block struct-bg">
        <h3>背景</h3>
        <div className="struct-bg-facts struct-bg-facts-2">
          <div>
            <span className="label">姓名</span>
            <p className="struct-bg-name">{parsedPreview.name || '暂无'}</p>
          </div>
          <div>
            <span className="label">年龄</span>
            <p>{parsedPreview.age != null ? `${parsedPreview.age} 岁` : '暂无'}</p>
          </div>
        </div>
        <div className="struct-bg-meta">
          <div>
            <span className="label">学历</span>
            {edus.length ? edus.map((e, i) => <p key={i}>{formatEdu(e)}</p>) : <p className="muted">暂无</p>}
          </div>
          <div>
            <span className="label">技能</span>
            <p className="skill-chips">
              {(parsedPreview.skills || []).length
                ? (parsedPreview.skills || []).map((s) => <span key={s}>{s}</span>)
                : <span className="muted-inline">暂无</span>}
            </p>
          </div>
        </div>
      </div>

      <div className="struct-block">
        <h3>获奖荣誉</h3>
        {awards.length ? (
          <ul className="award-list">
            {awards.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        ) : (
          <p className="muted">暂无（重新上传解析后可识别奖项段落）</p>
        )}
      </div>

      <div className="struct-block">
        <h3>实习</h3>
        <ExpList items={internships} empty="暂无实习经历" />
      </div>

      <div className="struct-block">
        <h3>项目</h3>
        {projects.length === 0 ? (
          <p className="muted">暂无项目</p>
        ) : (
          projects.map((p, i) => (
            <div key={i} className="struct-item">
              <strong>{p.name || '项目'}</strong>
              <ul>
                {(p.bullets || []).slice(0, 5).map((b, j) => (
                  <li key={j}>{b}</li>
                ))}
              </ul>
            </div>
          ))
        )}
      </div>

      {experiences.length > 0 ? (
        <div className="struct-block">
          <h3>工作经历</h3>
          <ExpList items={experiences} empty="暂无" />
        </div>
      ) : null}
    </div>
  )
}

export function ResumePage() {
  const qc = useQueryClient()
  const [selectedId, setSelectedId] = useState<string | null>(() => getActiveResumeId())
  const [workspaceTab, setWorkspaceTab] = useState<WorkspaceTab>(() =>
    getActiveResumeId() ? 'preview' : 'upload',
  )
  const [chatInput, setChatInput] = useState('请诊断我的简历')
  const [messages, setMessages] = useState<ChatBubble[]>([])
  const [streaming, setStreaming] = useState(false)
  const [threadId, setThreadId] = useState<string | null>(null)
  const [degradedReason, setDegradedReason] = useState<string | null>(null)
  const chatScrollRef = useRef<HTMLDivElement | null>(null)
  const [pickName, setPickName] = useState('')
  const [formatError, setFormatError] = useState('')
  const [rewriteDiff, setRewriteDiff] = useState<
    { before: string; after: string; changed?: boolean; section?: string; index?: number; bullet_index?: number }[]
  >([])
  const [rewriteMeta, setRewriteMeta] = useState('')

  const list = useQuery({
    queryKey: ['resumes'],
    queryFn: () => api<ResumeListItem[]>('/api/resume'),
  })

  // 必须上传或点击历史进入预览才激活；禁止默认沿用列表第一条
  const activeId = selectedId

  const detail = useQuery({
    queryKey: ['resume', activeId],
    enabled: !!activeId,
    queryFn: () => api<ResumeDetail>(`/api/resume/${activeId}`),
  })

  /** 缓存就绪后再切 tab，避免先跳转再空白等待 */
  function markResumeReady(resumeId: string, tab: WorkspaceTab = 'preview') {
    setSelectedId(resumeId)
    setActiveResumeId(resumeId)
    setWorkspaceTab(tab)
    void qc.invalidateQueries({ queryKey: ['workspace'] })
  }

  function seedResumeDetail(data: UploadResponse | ResumeDetail) {
    const detailData: ResumeDetail = {
      resume_id: data.resume_id,
      user_id: data.user_id,
      version: data.version,
      source_file:
        'source_file' in data && typeof data.source_file === 'string'
          ? data.source_file
          : String((data.parsed as Record<string, unknown>)?.original_filename || ''),
      parsed: data.parsed,
      diagnosis: data.diagnosis,
      created_at:
        'created_at' in data && typeof data.created_at === 'string'
          ? data.created_at
          : new Date().toISOString(),
    }
    qc.setQueryData(['resume', data.resume_id], detailData)
  }

  /** 打开历史简历：先拉详情，有数据再进预览 */
  async function openResumePreview(resumeId: string) {
    setSelectedId(resumeId)
    setActiveResumeId(resumeId)
    try {
      await qc.fetchQuery({
        queryKey: ['resume', resumeId],
        queryFn: () => api<ResumeDetail>(`/api/resume/${resumeId}`),
      })
      setWorkspaceTab('preview')
      void qc.invalidateQueries({ queryKey: ['workspace'] })
    } catch {
      // 保持在当前 tab；错误由 detail / 列表交互体现
    }
  }

  const upload = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData()
      fd.append('file', file)
      return api<UploadResponse>('/api/resume/upload', { method: 'POST', body: fd })
    },
    onSuccess: (data) => {
      // 上传响应已含结构化结果：先写入缓存再跳转，避免预览空白闪烁
      seedResumeDetail(data)
      markResumeReady(data.resume_id, 'preview')
      void qc.invalidateQueries({ queryKey: ['resumes'] })
    },
  })

  const rediagnose = useMutation({
    mutationFn: async () => {
      if (!activeId) throw new Error('请先上传或打开一份简历预览')
      return api<ResumeDetail['diagnosis']>(`/api/resume/${activeId}/diagnose`, { method: 'POST' })
    },
    onSuccess: async (diagnosis) => {
      if (!activeId) return
      const prev = qc.getQueryData<ResumeDetail>(['resume', activeId])
      if (prev) {
        qc.setQueryData(['resume', activeId], { ...prev, diagnosis })
      } else {
        await qc.fetchQuery({
          queryKey: ['resume', activeId],
          queryFn: () => api<ResumeDetail>(`/api/resume/${activeId}`),
        })
      }
      markResumeReady(activeId, 'issues')
      void qc.invalidateQueries({ queryKey: ['resumes'] })
    },
  })

  const rewriteMut = useMutation({
    mutationFn: async () => {
      if (!activeId) throw new Error('请先上传简历')
      return api<{ diff: typeof rewriteDiff; risk_flags?: string[]; degraded?: boolean }>(
        `/api/resume/${activeId}/rewrite`,
        { method: 'POST' },
      )
    },
    onSuccess: (data) => {
      setRewriteDiff(data.diff || [])
      setWorkspaceTab('rewrite')
      const flags = data.risk_flags?.length ? `风险：${data.risk_flags.join('；')}` : ''
      setRewriteMeta(data.degraded ? `规则改写${flags ? ` · ${flags}` : ''}` : `改写预览${flags ? ` · ${flags}` : ''}`)
    },
  })

  const confirmRewrite = useMutation({
    mutationFn: async () => {
      if (!activeId) throw new Error('请先上传简历')
      return api<{ resume_id: string }>(`/api/resume/${activeId}/rewrite/confirm`, {
        method: 'POST',
        body: JSON.stringify({ diff: rewriteDiff }),
      })
    },
    onSuccess: async (data) => {
      setRewriteDiff([])
      try {
        await qc.fetchQuery({
          queryKey: ['resume', data.resume_id],
          queryFn: () => api<ResumeDetail>(`/api/resume/${data.resume_id}`),
        })
      } catch {
        /* still jump; preview may refetch */
      }
      markResumeReady(data.resume_id, 'preview')
      void qc.invalidateQueries({ queryKey: ['resumes'] })
    },
  })

  const clearAll = useMutation({
    mutationFn: async () =>
      api<{ deleted_count: number; message?: string }>('/api/resume', { method: 'DELETE' }),
    onSuccess: () => {
      setSelectedId(null)
      setActiveResumeId(null)
      setRewriteDiff([])
      setThreadId(null)
      setMessages([])
      setWorkspaceTab('upload')
      qc.invalidateQueries({ queryKey: ['resumes'] })
      qc.invalidateQueries({ queryKey: ['resume'] })
      qc.invalidateQueries({ queryKey: ['workspace'] })
      qc.invalidateQueries({ queryKey: ['jds'] })
      qc.invalidateQueries({ queryKey: ['profile'] })
    },
  })

  const issues = detail.data?.diagnosis?.issues || []
  const warnings = ((detail.data?.parsed?.parse_warnings as string[] | undefined) || []).filter(
    (w) =>
      !/DeepSeek|结构化解析|文本来源|OCR|winocr|scale=|pdf.?文本层|text-?layer|docx|子进程|max_pages/i.test(
        w,
      ),
  )
  const parsedPreview = useMemo((): ParsedPreview | null => {
    if (!detail.data?.parsed) return null
    const p = detail.data.parsed as Record<string, unknown>
    return {
      name: (p.name as string | null | undefined) ?? null,
      age: typeof p.age === 'number' ? p.age : null,
      gender: (p.gender as string | null | undefined) ?? null,
      phone: (p.phone as string | null | undefined) ?? null,
      email: (p.email as string | null | undefined) ?? null,
      skills: (p.skills as string[] | undefined) || [],
      educations: (p.educations as EduItem[] | undefined) || [],
      awards: (p.awards as string[] | undefined) || [],
      internships: (p.internships as ExpItem[] | undefined) || [],
      experiences: (p.experiences as ExpItem[] | undefined) || [],
      projects: (p.projects as ProjItem[] | undefined) || [],
    }
  }, [detail.data])

  function onNav(id: WorkspaceTab) {
    if (id === 'upload') {
      setWorkspaceTab('upload')
      return
    }
    if (!activeId) {
      setWorkspaceTab('upload')
      return
    }
    if (id === 'rewrite') {
      setWorkspaceTab('rewrite')
      if (!rewriteDiff.length && !rewriteMut.isPending) rewriteMut.mutate()
      return
    }
    setWorkspaceTab(id)
  }

  useEffect(() => {
    const el = chatScrollRef.current
    if (!el) return
    el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
  }, [messages, streaming])

  async function runChat() {
    if (!activeId) return
    const q = chatInput.trim()
    if (!q || streaming) return
    setChatInput('')
    setStreaming(true)
    setDegradedReason(null)
    setMessages((prev) => [...prev, { role: 'user', text: q }])
    try {
      const { answer, threadId: tid } = await streamChat(
        {
          query: q,
          resume_id: activeId,
          thread_id: threadId,
        },
        {
          onDegraded: (reason) => setDegradedReason(String(reason || '已降级')),
        },
      )
      if (tid) setThreadId(tid)
      setMessages((prev) => [...prev, { role: 'agent', text: answer || '（无内容）' }])
      // 会话诊断会写回 diagnosis，刷新问题清单与角标
      qc.invalidateQueries({ queryKey: ['resume', activeId] })
      qc.invalidateQueries({ queryKey: ['resumes'] })
    } catch (err) {
      setMessages((prev) => [...prev, { role: 'system', text: err instanceof Error ? err.message : '失败' }])
    } finally {
      setStreaming(false)
    }
  }

  const panelTitle =
    workspaceTab === 'upload'
      ? '上传与版本库'
      : workspaceTab === 'preview'
        ? '结构化预览'
        : workspaceTab === 'issues'
          ? `问题清单（${issues.length}）`
          : workspaceTab === 'chat'
            ? '会话诊断'
            : '改写预览'

  const isChatTab = workspaceTab === 'chat'

  return (
    <div className={`page resume-page${isChatTab ? ' resume-page--chat' : ''}`}>
      <div className="page-head resume-page-head">
        <div>
          <h1>简历分析</h1>
        </div>
      </div>

      {degradedReason ? (
        <div className="degraded-banner" role="status">
          当前为降级模式：{degradedReason}
        </div>
      ) : null}
      <InterruptCard
        onResolved={() => {
          qc.invalidateQueries({ queryKey: ['resume', activeId] })
          qc.invalidateQueries({ queryKey: ['resumes'] })
        }}
      />

      <nav className="resume-nav" aria-label="简历分析步骤">
        {NAV.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`resume-nav-btn${workspaceTab === item.id ? ' active' : ''}`}
            onClick={() => onNav(item.id)}
          >
            {item.label}
            {item.id === 'issues' && issues.length > 0 ? (
              <em className="resume-nav-badge">{issues.length}</em>
            ) : null}
          </button>
        ))}
      </nav>

      <section className={`panel resume-panel${isChatTab ? ' resume-panel--chat' : ''}`}>
        {!isChatTab ? (
          <div className="row-between resume-panel-head">
            <h2>{panelTitle}</h2>
            {workspaceTab === 'preview' || workspaceTab === 'issues' ? (
              <button
                type="button"
                className="resume-nav-btn ghost"
                onClick={() => rediagnose.mutate()}
                disabled={rediagnose.isPending || !activeId}
              >
                {rediagnose.isPending ? '分析中…' : '重新分析'}
              </button>
            ) : null}
            {workspaceTab === 'rewrite' && rewriteDiff.length > 0 ? (
              <button type="button" className="resume-nav-btn ghost" onClick={() => confirmRewrite.mutate()} disabled={confirmRewrite.isPending}>
                {confirmRewrite.isPending ? '保存中…' : '确认并保存新版本'}
              </button>
            ) : null}
          </div>
        ) : null}

        {workspaceTab === 'upload' && (
          <>
            <label className={`file-drop${upload.isPending ? ' busy' : ''}`}>
              <input
                type="file"
                accept=".pdf,application/pdf"
                disabled={upload.isPending}
                onChange={(e) => {
                  const f = e.target.files?.[0]
                  setPickName(f?.name || '')
                  e.target.value = ''
                  if (!f) return
                  if (!f.name.toLowerCase().endsWith('.pdf')) {
                    setFormatError('格式错误：仅支持 PDF 文件')
                    return
                  }
                  setFormatError('')
                  upload.mutate(f)
                }}
              />
              <span className="file-drop-icon" aria-hidden />
              <span className="file-drop-title">{upload.isPending ? '正在解析…' : '点击选择简历 PDF'}</span>
              <span className="file-drop-sub">{pickName || '仅支持 PDF，未选择文件'}</span>
            </label>
            {formatError && <p className="error">{formatError}</p>}
            {upload.isError && <p className="error">{(upload.error as Error).message}</p>}

            <div className="match-recent">
              <div className="row-between">
                <h3>当前简历记录</h3>
                {(list.data?.length || 0) > 0 ? (
                  <button
                    type="button"
                    className="resume-nav-btn ghost"
                    disabled={clearAll.isPending}
                    onClick={() => {
                      if (window.confirm('确认清空本账号当前简历记录？')) clearAll.mutate()
                    }}
                  >
                    {clearAll.isPending ? '清空中…' : '删除记录'}
                  </button>
                ) : null}
              </div>
              {!list.data?.length ? (
                <p className="muted">暂无记录。</p>
              ) : (
                <ul className="match-recent-list">
                  {(list.data || []).slice(0, 1).map((r) => {
                    const label = resumeDisplayName(r)
                    const meta = [
                      r.name || '—',
                      r.age != null ? `${r.age}岁` : null,
                      r.education_summary || null,
                    ]
                      .filter(Boolean)
                      .join(' · ')
                    const statusLabel = r.issue_count > 0 ? `${r.issue_count} 个问题` : '已解析'
                    return (
                      <li key={r.resume_id}>
                        <button
                          type="button"
                          className="match-hist-btn"
                          onClick={() => openResumePreview(r.resume_id)}
                          title={r.original_filename || label}
                        >
                          <span className="match-hist-line1">
                            <strong>{label}</strong>
                            <em>{statusLabel}</em>
                          </span>
                          <span className="match-hist-line2">
                            简历分析 · {meta || '—'} · {new Date(r.created_at).toLocaleString()}
                          </span>
                        </button>
                      </li>
                    )
                  })}
                </ul>
              )}
            </div>
          </>
        )}

        {workspaceTab === 'preview' && (
          <>
            {!detail.data && (detail.isLoading || detail.isFetching) ? (
              <p className="muted">正在加载结构化预览…</p>
            ) : !detail.data ? (
              <p className="muted">请先上传，或点击当前简历记录进入结构化预览。</p>
            ) : (
              <>
                {warnings.length > 0 && (
                  <div className="warn">
                    {warnings.map((w) => (
                      <div key={w}>{w}</div>
                    ))}
                  </div>
                )}
                <StructPreview parsedPreview={parsedPreview} />
              </>
            )}
          </>
        )}

        {workspaceTab === 'issues' && (
          <>
            {issues.length === 0 ? (
              <p className="muted">暂无问题，可点击右上角「重新分析」。</p>
            ) : (
              <ul className="issue-list">
                {issues.map((issue, idx) => (
                  <li key={`${issue.section}-${issue.item}-${idx}`} className="issue-item">
                    <div className="issue-meta">
                      <span className={`sev ${issue.severity}`}>
                        {SEV_LABEL[issue.severity] || issue.severity}
                      </span>
                      <strong className="issue-type">
                        {ISSUE_TYPE_LABEL[issue.type] || issue.type}
                      </strong>
                      {issue.section ? (
                        <span className="issue-section">
                          {SECTION_LABEL[issue.section] || issue.section}
                        </span>
                      ) : null}
                    </div>
                    <p className="issue-detail">{issue.detail}</p>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}

        {isChatTab && (
          <div className="resume-chat-panel">
            <div ref={chatScrollRef} className="chat-bubbles resume-session-bubbles wx-chat">
              {messages.length === 0 && !streaming ? (
                <p className="muted wx-chat-empty">输入问题后提交，例如「请诊断我的简历」。</p>
              ) : (
                <>
                  {messages.map((m, i) => (
                    <div key={i} className={`bubble wx-bubble ${m.role}`}>
                      <div className="bubble-text">{m.text}</div>
                    </div>
                  ))}
                  {streaming ? (
                    <div className="bubble wx-bubble agent typing" aria-live="polite" aria-label="正在输入">
                      <div className="typing-dots" aria-hidden>
                        <span />
                        <span />
                        <span />
                      </div>
                    </div>
                  ) : null}
                </>
              )}
            </div>
            <div className="composer wx-composer">
              <input
                value={chatInput}
                onChange={(e) => setChatInput(e.target.value)}
                placeholder="输入消息…"
                disabled={streaming}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !streaming) runChat()
                }}
              />
              <button
                type="button"
                className="resume-chat-submit"
                onClick={runChat}
                disabled={streaming || !activeId || !chatInput.trim()}
              >
                {streaming ? '…' : '发送'}
              </button>
            </div>
          </div>
        )}

        {workspaceTab === 'rewrite' && (
          <>
            {rewriteMeta ? <p className="muted">{rewriteMeta}</p> : null}
            {rewriteMut.isPending ? <p className="muted">正在生成改写…</p> : null}
            {!rewriteMut.isPending && rewriteDiff.length === 0 ? (
              <p className="muted">尚未生成改写。可再次点击顶部「生成改写」。</p>
            ) : (
              <ul className="issue-list">
                {rewriteDiff
                  .filter((d) => d.changed)
                  .map((d, i) => (
                    <li key={i} style={{ gridTemplateColumns: '1fr' }}>
                      <div className="muted">原文：{d.before}</div>
                      <div>
                        <strong>建议：</strong>
                        {d.after}
                      </div>
                    </li>
                  ))}
              </ul>
            )}
            {rewriteDiff.length > 0 && !rewriteDiff.some((d) => d.changed) && (
              <p className="muted">本轮无建议修改句。</p>
            )}
          </>
        )}
      </section>
    </div>
  )
}
