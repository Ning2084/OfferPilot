import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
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

type GapNode = {
  id: string
  name: string
  category?: string | null
  status: 'have' | 'missing' | 'prereq' | string
}

type GapEdge = {
  src: string
  dst: string
  rel: string
  weight?: number
}

type GapItem = {
  skill: string
  skill_name?: string
  blocks_roles: string[]
  prereq_chain: string[]
  fix_targets: string[]
  priority: number
}

type GapGraphResponse = {
  resume_id: string
  jd_id?: string | null
  nodes: GapNode[]
  edges: GapEdge[]
  gaps: GapItem[]
  warnings: string[]
  degraded: boolean
  match_preview?: { score?: number }
}

type LayoutNode = GapNode & { x: number; y: number }

const W = 920
const H = 420
const STATUS_COL: Record<string, number> = { have: 0, prereq: 1, missing: 2 }

function layoutNodes(nodes: GapNode[]): LayoutNode[] {
  const buckets: Record<string, GapNode[]> = { have: [], prereq: [], missing: [], other: [] }
  for (const n of nodes) {
    const key = n.status in STATUS_COL ? n.status : 'other'
    buckets[key].push(n)
  }
  const colX = [140, 460, 780]
  const out: LayoutNode[] = []
  ;(['have', 'prereq', 'missing'] as const).forEach((status, col) => {
    const list = buckets[status]
    const n = Math.max(list.length, 1)
    list.forEach((node, i) => {
      const y = 70 + ((H - 100) * (i + 1)) / (n + 1)
      out.push({ ...node, x: colX[col], y })
    })
  })
  buckets.other.forEach((node, i) => {
    out.push({ ...node, x: 460, y: 40 + i * 36 })
  })
  return out
}

function statusColor(status: string) {
  if (status === 'have') return '#0f6a5a'
  if (status === 'missing') return '#b42318'
  if (status === 'prereq') return '#9a6700'
  return '#667085'
}

function GapSvgGraph({
  nodes,
  edges,
  selectedId,
  onSelect,
}: {
  nodes: GapNode[]
  edges: GapEdge[]
  selectedId: string | null
  onSelect: (id: string) => void
}) {
  const laid = useMemo(() => layoutNodes(nodes), [nodes])
  const byId = useMemo(() => Object.fromEntries(laid.map((n) => [n.id, n])), [laid])

  if (!nodes.length) {
    return <p className="muted">暂无节点可绘制。请先确保简历与 JD 已就绪后生成图谱。</p>
  }

  return (
    <div className="gap-svg-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} className="gap-svg" role="img" aria-label="技能差距关系图">
        <defs>
          <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto">
            <path d="M0,0 L7,3 L0,6 Z" fill="#8a8172" />
          </marker>
        </defs>
        <text x="140" y="28" textAnchor="middle" className="gap-col-label">
          已有
        </text>
        <text x="460" y="28" textAnchor="middle" className="gap-col-label">
          前置
        </text>
        <text x="780" y="28" textAnchor="middle" className="gap-col-label">
          缺失
        </text>
        {edges.map((e, i) => {
          const a = byId[e.src]
          const b = byId[e.dst]
          if (!a || !b) return null
          const midX = (a.x + b.x) / 2
          const midY = (a.y + b.y) / 2 - 12
          const active = selectedId === e.src || selectedId === e.dst
          return (
            <g key={`${e.src}-${e.dst}-${i}`}>
              <path
                d={`M ${a.x + 52} ${a.y} C ${midX} ${a.y}, ${midX} ${b.y}, ${b.x - 52} ${b.y}`}
                fill="none"
                stroke={active ? '#0f6a5a' : '#c4bba8'}
                strokeWidth={active ? 2.5 : 1.5}
                markerEnd="url(#arrow)"
                opacity={selectedId && !active ? 0.25 : 1}
              />
              <text x={midX} y={midY} textAnchor="middle" className="gap-edge-label" opacity={active ? 1 : 0.7}>
                {e.rel}
              </text>
            </g>
          )
        })}
        {laid.map((n) => {
          const active = selectedId === n.id
          const fill = statusColor(n.status)
          return (
            <g
              key={n.id}
              transform={`translate(${n.x}, ${n.y})`}
              style={{ cursor: 'pointer' }}
              onClick={() => onSelect(n.id)}
            >
              <rect
                x={-52}
                y={-22}
                width={104}
                height={44}
                rx={10}
                fill={active ? fill : '#fffdf8'}
                stroke={fill}
                strokeWidth={active ? 2.5 : 1.5}
                opacity={selectedId && !active ? 0.45 : 1}
              />
              <text
                textAnchor="middle"
                y={4}
                fill={active ? '#fff' : fill}
                fontSize={12}
                fontWeight={600}
              >
                {n.name.length > 10 ? `${n.name.slice(0, 9)}…` : n.name}
              </text>
            </g>
          )
        })}
      </svg>
      <div className="gap-legend">
        <span>
          <i style={{ background: '#0f6a5a' }} /> 已有
        </span>
        <span>
          <i style={{ background: '#9a6700' }} /> 前置
        </span>
        <span>
          <i style={{ background: '#b42318' }} /> 缺失
        </span>
      </div>
    </div>
  )
}

export function GapPage() {
  const [resumeId, setResumeId] = useState('')
  const [jdId, setJdId] = useState('')
  const [graph, setGraph] = useState<GapGraphResponse | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [chatInput, setChatInput] = useState('我该先学什么？请给出补齐因果链')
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
  const activeJdId = jdId || jds.data?.[0]?.jd_id || ''

  const buildMut = useMutation({
    mutationFn: async () => {
      const qs = new URLSearchParams()
      if (activeResumeId) qs.set('resume_id', activeResumeId)
      if (activeJdId) qs.set('jd_id', activeJdId)
      return api<GapGraphResponse>(`/api/gap-graph?${qs.toString()}`)
    },
    onSuccess: (data) => {
      setGraph(data)
      setSelectedId(data.gaps[0]?.skill || data.nodes.find((n) => n.status === 'missing')?.id || null)
    },
  })

  const selectedGap = graph?.gaps.find((g) => g.skill === selectedId)
  const selectedNode = graph?.nodes.find((n) => n.id === selectedId)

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
          intent_hint: 'gap_graph',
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
        <strong>差距图谱</strong>
      </header>

      {!resumes.data?.length && (
        <div className="warn">
          尚未上传简历。请先前往 <Link to="/resume">简历分析</Link>。
        </div>
      )}
      {!jds.data?.length && (
        <div className="warn">
          尚未保存 JD。请先前往 <Link to="/jd">JD 匹配</Link> 解析并保存。
        </div>
      )}

      <section className="panel">
        <h2>选择上下文</h2>
        <div className="gap-controls">
          <label>
            简历
            <select value={activeResumeId} onChange={(e) => setResumeId(e.target.value)}>
              {(resumes.data || []).map((r) => (
                <option key={r.resume_id} value={r.resume_id}>
                  v{r.version} {r.name || ''} · 问题 {r.issue_count}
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
          <button
            type="button"
            disabled={buildMut.isPending || !activeResumeId || !activeJdId}
            onClick={() => buildMut.mutate()}
          >
            {buildMut.isPending ? '生成中…' : '生成差距图谱'}
          </button>
        </div>
        {buildMut.isError && <p className="error">{(buildMut.error as Error).message}</p>}
      </section>

      {graph && (
        <>
          <section className="panel">
            <div className="row-between">
              <h2>关系图（SVG）</h2>
              <span className="muted">
                {graph.degraded ? '降级关键词链' : '知识边表'} · 匹配预览{' '}
                {graph.match_preview?.score ?? '—'}
              </span>
            </div>
            {(graph.warnings || []).length > 0 && (
              <div className="warn">
                {graph.warnings.map((w) => (
                  <div key={w}>{w}</div>
                ))}
              </div>
            )}
            <GapSvgGraph
              nodes={graph.nodes}
              edges={graph.edges}
              selectedId={selectedId}
              onSelect={setSelectedId}
            />
          </section>

          <section className="panel">
            <h2>节点详情</h2>
            {selectedNode ? (
              <div className="gap-detail">
                <p>
                  <strong>{selectedNode.name}</strong>{' '}
                  <span className="pill">{selectedNode.status}</span>
                </p>
                {selectedGap ? (
                  <>
                    <p className="muted">优先级 #{selectedGap.priority}</p>
                    <p>卡住角色：{(selectedGap.blocks_roles || []).join('、') || '—'}</p>
                    <p>补齐链：{(selectedGap.prereq_chain || []).join(' → ') || '—'}</p>
                    <ul className="issue-list">
                      {(selectedGap.fix_targets || []).map((t) => (
                        <li key={t} style={{ gridTemplateColumns: '1fr' }}>
                          {t}
                        </li>
                      ))}
                    </ul>
                  </>
                ) : (
                  <p className="muted">该节点无独立缺口条目（可能为已有技能或链上前置）。</p>
                )}
              </div>
            ) : (
              <p className="muted">点击图中节点查看补齐建议。</p>
            )}
          </section>

          <section className="panel">
            <h2>补齐顺序（{graph.gaps.length}）</h2>
            <ul className="issue-list">
              {graph.gaps.map((g) => (
                <li
                  key={g.skill}
                  style={{ cursor: 'pointer' }}
                  onClick={() => setSelectedId(g.skill)}
                >
                  <span className="sev medium">#{g.priority}</span>
                  <strong>{g.skill_name || g.skill}</strong>
                  <span>{(g.prereq_chain || []).join(' → ')}</span>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}

      <section className="panel chat-panel">
        <h2>差距对话（LangGraph / gap_graph）</h2>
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
            disabled={streaming || !activeResumeId || !activeJdId}
          >
            {streaming ? '运行中…' : '发送'}
          </button>
        </div>
      </section>
    </div>
  )
}
