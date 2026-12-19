import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation } from '@tanstack/react-query'
import { api } from '../api/client'
import { displayJobTitle } from '../lib/jobTitle'
import { getSelectedJdId, setSelectedJdId } from '../lib/sessionContext'
import { useWorkspace } from '../lib/useWorkspace'

const STATUS_LABEL: Record<string, string> = {
  have: '已有',
  missing: '缺失',
  prereq: '前置',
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
  priority_reason?: string
}

type LearningStep = {
  step: number
  skill_id: string
  title: string
  why?: string
  project_hint?: string
  depends_on?: string[]
}

type GapGraphResponse = {
  resume_id: string
  jd_id?: string | null
  nodes: GapNode[]
  edges: GapEdge[]
  gaps: GapItem[]
  learning_path?: LearningStep[]
  warnings: string[]
  degraded: boolean
  match_preview?: { score?: number }
  provider?: string
}

type LayoutNode = GapNode & { x: number; y: number; label: string; w: number }

/** Canvas grows with rows but stays one frame via meet scaling (no scroll). */
const VIEW_W = 980
const COL_X = { have: 150, prereq: 490, missing: 830 }
const TOP = 52
const BOTTOM = 28
const MIN_ROW = 46
const PILL_H = 28

function shortLabel(name: string, max = 11): string {
  const t = (name || '').trim()
  if (t.length <= max) return t
  return `${t.slice(0, max - 1)}…`
}

function pillWidth(label: string): number {
  // approx CJK/latin mix width
  let units = 0
  for (const ch of label) units += /[\u4e00-\u9fff]/.test(ch) ? 1.15 : 0.62
  return Math.min(148, Math.max(64, Math.ceil(units * 11) + 22))
}

function layoutNodes(nodes: GapNode[]): { laid: LayoutNode[]; viewH: number } {
  const buckets: Record<string, GapNode[]> = { have: [], prereq: [], missing: [], other: [] }
  for (const n of nodes) {
    if (n.status === 'have' || n.status === 'prereq' || n.status === 'missing') buckets[n.status].push(n)
    else buckets.other.push(n)
  }
  if (buckets.other.length) buckets.prereq.push(...buckets.other)

  const maxCol = Math.max(buckets.have.length, buckets.prereq.length, buckets.missing.length, 1)
  const usable = Math.max(maxCol * MIN_ROW, 220)
  const viewH = TOP + usable + BOTTOM

  const out: LayoutNode[] = []
  for (const status of ['have', 'prereq', 'missing'] as const) {
    const list = buckets[status]
    const x = COL_X[status]
    const n = Math.max(list.length, 1)
    list.forEach((node, i) => {
      const y = TOP + (usable * (i + 0.5)) / n
      const label = shortLabel(node.name)
      out.push({ ...node, x, y, label, w: pillWidth(label) })
    })
  }
  return { laid: out, viewH }
}

function edgePath(a: LayoutNode, b: LayoutNode, bend: number): string {
  // connect pill edges instead of centers to reduce label/edge clash
  const x1 = a.x + a.w / 2
  const x2 = b.x - b.w / 2
  const dx = x2 - x1
  const c1x = x1 + dx * 0.35
  const c2x = x1 + dx * 0.65
  return `M ${x1} ${a.y} C ${c1x} ${a.y + bend}, ${c2x} ${b.y + bend}, ${x2} ${b.y}`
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
  const { laid, viewH } = useMemo(() => layoutNodes(nodes), [nodes])
  const byId = useMemo(() => Object.fromEntries(laid.map((n) => [n.id, n])), [laid])

  const edgeDraw = useMemo(() => {
    const pairs = new Map<string, number>()
    return edges
      .map((e, i) => {
        const a = byId[e.src]
        const b = byId[e.dst]
        if (!a || !b) return null
        const key = `${e.src}|${e.dst}`
        const idx = pairs.get(key) || 0
        pairs.set(key, idx + 1)
        const bend = (idx % 2 === 0 ? 1 : -1) * (14 + idx * 10)
        return { e, a, b, bend, i }
      })
      .filter(Boolean) as { e: GapEdge; a: LayoutNode; b: LayoutNode; bend: number; i: number }[]
  }, [edges, byId])

  if (!nodes.length) {
    return <p className="muted">暂无节点可绘制。请选择岗位后点击「生成图谱」。</p>
  }

  return (
    <div className="gap-svg-wrap">
      <svg
        viewBox={`0 0 ${VIEW_W} ${viewH}`}
        className="gap-svg"
        role="img"
        aria-label="技能差距关系图"
        preserveAspectRatio="xMidYMid meet"
      >
        <defs>
          <marker id="gap-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">
            <path d="M0,0 L6,3 L0,6 Z" fill="#7a8699" />
          </marker>
          <marker id="gap-arrow-active" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">
            <path d="M0,0 L6,3 L0,6 Z" fill="#0f6e56" />
          </marker>
        </defs>
        <text x={COL_X.have} y="26" textAnchor="middle" className="gap-col-label">
          已有
        </text>
        <text x={COL_X.prereq} y="26" textAnchor="middle" className="gap-col-label">
          前置
        </text>
        <text x={COL_X.missing} y="26" textAnchor="middle" className="gap-col-label">
          缺失
        </text>

        {edgeDraw.map(({ e, a, b, bend, i }) => {
          const active = selectedId === e.src || selectedId === e.dst
          const midX = (a.x + a.w / 2 + b.x - b.w / 2) / 2
          const midY = (a.y + b.y) / 2 + bend * 0.45
          return (
            <g key={`${e.src}-${e.dst}-${e.rel}-${i}`}>
              <path
                d={edgePath(a, b, bend)}
                className={active ? 'gap-edge active' : 'gap-edge'}
                fill="none"
                markerEnd={active ? 'url(#gap-arrow-active)' : 'url(#gap-arrow)'}
              />
              {active && (
                <text x={midX} y={midY - 2} textAnchor="middle" className="gap-edge-label">
                  {e.rel}
                </text>
              )}
            </g>
          )
        })}

        {laid.map((n) => {
          const active = n.id === selectedId
          const fill =
            n.status === 'have' ? '#0f6e56' : n.status === 'prereq' ? '#9a6700' : '#b42318'
          const x = n.x - n.w / 2
          const y = n.y - PILL_H / 2
          return (
            <g key={n.id} style={{ cursor: 'pointer' }} onClick={() => onSelect(n.id)}>
              {active && (
                <rect
                  x={x - 3}
                  y={y - 3}
                  width={n.w + 6}
                  height={PILL_H + 6}
                  rx={(PILL_H + 6) / 2}
                  fill="none"
                  stroke={fill}
                  strokeWidth={2}
                  opacity={0.35}
                />
              )}
              <rect
                x={x}
                y={y}
                width={n.w}
                height={PILL_H}
                rx={PILL_H / 2}
                fill={fill}
                opacity={0.94}
              />
              <title>{n.name}</title>
              <text
                x={n.x}
                y={n.y + 4}
                textAnchor="middle"
                className="gap-node-label on-pill"
              >
                {n.label}
              </text>
            </g>
          )
        })}
      </svg>
      <div className="gap-legend">
        <span>
          <i style={{ background: '#0f6e56' }} /> 已有
        </span>
        <span>
          <i style={{ background: '#9a6700' }} /> 前置
        </span>
        <span>
          <i style={{ background: '#b42318' }} /> 缺失
        </span>
        <span className="muted">文字在节点内 · 悬停看全名 · 选中显示边类型</span>
      </div>
    </div>
  )
}

export function GapPage() {
  const workspace = useWorkspace()
  const [jdId, setJdId] = useState(() => getSelectedJdId() || '')
  const [graph, setGraph] = useState<GapGraphResponse | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const hasResume = !!workspace.data?.gates.has_resume
  const hasMatch = !!workspace.data?.gates.has_match
  const canEnter = !!workspace.data?.gates.can_gap
  const activeResumeId = workspace.data?.resume?.resume_id || ''
  const resumeLabel = workspace.data?.resume?.label || '当前简历'

  const jobs = (workspace.data?.jobs || []).map((j) => ({
    jd_id: j.jd_id,
    title: displayJobTitle(j.title),
    score: j.match_score,
  }))

  const activeJdId = jdId || getSelectedJdId() || jobs[0]?.jd_id || ''
  const activeJobTitle = jobs.find((j) => j.jd_id === activeJdId)?.title || '目标岗位'
  const canBuild = canEnter && !!activeResumeId && !!activeJdId

  const buildMut = useMutation({
    mutationFn: async () => {
      const qs = new URLSearchParams()
      qs.set('resume_id', activeResumeId)
      qs.set('jd_id', activeJdId)
      return api<GapGraphResponse>(`/api/gap-graph?${qs.toString()}`)
    },
    onSuccess: (data) => {
      setGraph(data)
      setSelectedId(data.gaps[0]?.skill || data.nodes.find((n) => n.status === 'missing')?.id || null)
    },
  })

  const selectedGap = graph?.gaps.find((g) => g.skill === selectedId)
  const selectedNode = graph?.nodes.find((n) => n.id === selectedId)

  return (
    <div className="page module-page">
      <div className="page-head">
        <div>
          <h1>差距图谱</h1>
          <p>看清先补什么技能、卡住什么角色。需先有简历与至少一次岗位匹配。</p>
        </div>
      </div>

      {!hasResume && (
        <div className="warn">
          请先完成 <Link to="/resume">简历分析</Link> 上传并解析简历。
        </div>
      )}
      {hasResume && !hasMatch && (
        <div className="warn">
          请先完成 <Link to="/jd">岗位匹配</Link>，匹配结果落库后即可生成差距图谱。
        </div>
      )}

      {canEnter && (
        <section className="panel">
          <h2>生成条件</h2>
          <div className="match-toolbar match-toolbar-compact">
            <label className="match-toolbar-field match-toolbar-resume">
              <span className="muted">当前简历</span>
              <input value={resumeLabel} readOnly className="match-input" style={{ margin: 0 }} />
            </label>
            <label className="match-toolbar-field match-toolbar-resume">
              <span className="muted">匹配岗位</span>
              <select
                value={activeJdId}
                onChange={(e) => {
                  setJdId(e.target.value)
                  setSelectedJdId(e.target.value || null)
                }}
              >
                {jobs.map((j) => (
                  <option key={j.jd_id} value={j.jd_id}>
                    {j.title}
                    {j.score != null ? ` · ${j.score}分` : ''}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="resume-nav-btn solid"
              disabled={!canBuild || buildMut.isPending}
              onClick={() => {
                setGraph(null)
                buildMut.mutate()
              }}
            >
              {buildMut.isPending ? '生成中…' : '生成图谱'}
            </button>
          </div>
          {buildMut.isError && <p className="error">{(buildMut.error as Error).message}</p>}
        </section>
      )}

      {graph && (
        <>
          <section className="panel">
            <div className="row-between">
              <h2>关系图 · {activeJobTitle}</h2>
              <span className="muted">
                匹配参考分 {graph.match_preview?.score ?? '—'} · {graph.nodes.length} 节点 /{' '}
                {graph.edges.length} 边
              </span>
            </div>
            {(graph.warnings || []).filter(
              (w) =>
                !/DeepSeek|deepseek|降级|关键词差距|图谱无匹配|已跳过孤立|归并到相关图谱/i.test(w),
            ).length > 0 && (
              <div className="warn">
                {(graph.warnings || [])
                  .filter(
                    (w) =>
                      !/DeepSeek|deepseek|降级|关键词差距|图谱无匹配|已跳过孤立|归并到相关图谱/i.test(
                        w,
                      ),
                  )
                  .map((w) => (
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
                  <span className="pill">{STATUS_LABEL[selectedNode.status] || selectedNode.status}</span>
                </p>
                {selectedGap ? (
                  <>
                    <p className="muted">优先级 #{selectedGap.priority}</p>
                    <p>卡住角色：{(selectedGap.blocks_roles || []).join('、') || '—'}</p>
                    <p>补齐链：{(selectedGap.prereq_chain || []).join(' → ') || '—'}</p>
                    <ul className="issue-list">
                      {(selectedGap.fix_targets || []).map((t) => (
                        <li key={t} className="issue-item">
                          <p className="issue-detail">{t}</p>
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
            <h2>
              技术路线
              {(graph.learning_path?.length || graph.gaps.length)
                ? `（${graph.learning_path?.length || graph.gaps.length}）`
                : ''}
            </h2>
            {graph.learning_path && graph.learning_path.length > 0 ? (
              <ol className="issue-list" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
                {graph.learning_path.map((step) => (
                  <li
                    key={`${step.step}-${step.skill_id}`}
                    className="issue-item"
                    style={{ cursor: 'pointer' }}
                    onClick={() => setSelectedId(step.skill_id)}
                  >
                    <div className="issue-meta">
                      <span className="sev medium">#{step.step}</span>
                      <strong className="issue-type">{step.title}</strong>
                    </div>
                    {step.why ? <p className="issue-detail">{step.why}</p> : null}
                    {step.project_hint ? (
                      <p className="muted" style={{ marginTop: 4 }}>
                        项目锚点：{step.project_hint}
                      </p>
                    ) : null}
                    {(step.depends_on || []).length > 0 ? (
                      <p className="muted" style={{ marginTop: 2 }}>
                        依赖：{(step.depends_on || []).join(' → ')}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ol>
            ) : (
              <ul className="issue-list">
                {graph.gaps.map((g) => (
                  <li
                    key={g.skill}
                    className="issue-item"
                    style={{ cursor: 'pointer' }}
                    onClick={() => setSelectedId(g.skill)}
                  >
                    <div className="issue-meta">
                      <span className="sev medium">#{g.priority}</span>
                      <strong className="issue-type">{g.skill_name || g.skill}</strong>
                    </div>
                    <p className="issue-detail">{(g.prereq_chain || []).join(' → ') || '—'}</p>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  )
}
