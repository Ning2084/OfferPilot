import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { api, isBackendUnavailable } from '../api/client'

type Suite = 'all' | 'agent' | 'rag'

type AgentBlock = {
  metrics?: Record<string, number | null>
  thresholds?: Record<string, number>
  gates?: Record<string, boolean>
  pass?: boolean
  comparison?: { note?: string; A?: number; B?: number; C?: number }
  cases?: Array<{
    id?: string
    A?: { ok?: boolean }
    B?: { ok?: boolean }
    C?: { tool_ok?: boolean; latency_ms?: number; ok?: boolean }
  }>
}

type RagBlock = {
  metrics?: Record<string, number | null>
  thresholds_sop?: Record<string, number>
  thresholds_soft?: Record<string, number>
  gates?: Record<string, boolean>
  pass?: boolean
  mode?: string
  note?: string
  cases?: Array<{ id?: string; hits?: number; scores?: Record<string, number> }>
}

type CacheStats = {
  hits?: number
  misses?: number
  stores?: number
  lookups?: number
  hit_rate?: number | null
  file_entries?: number
  note?: string
}

type EvalReport = {
  ok?: boolean
  suite?: string
  generated_at?: string
  report_path?: string
  agent?: AgentBlock
  rag?: RagBlock
  compress_cache?: CacheStats
  error?: string
}

type HistoryPoint = {
  generated_at?: string
  filename?: string
  task_success_rate_C?: number | null
  tool_call_accuracy?: number | null
  tool_call_count?: number | null
  faithfulness?: number | null
  context_recall?: number | null
  context_precision?: number | null
  answer_relevancy?: number | null
  comparison_A?: number | null
  comparison_B?: number | null
  comparison_C?: number | null
  rag_hits_avg?: number | null
}

type HistoryResp = {
  ok?: boolean
  count?: number
  points?: HistoryPoint[]
}

type ResilienceStatus = {
  compress?: {
    target_ratio?: number
    threshold_chars?: number
    cache_ttl_sec?: number
    cache?: CacheStats
  }
}

type CompressDemo = {
  ok?: boolean
  stats?: {
    raw_chars?: number
    compressed_chars?: number
    ratio?: number
    compressed_by?: string
    target_met?: boolean
    evidence_hash?: string
  }
  retrieve_ok?: boolean
  retrieve_chars?: number
  cache?: CacheStats
}

function pct(v: number | null | undefined, digits = 0) {
  if (v == null || Number.isNaN(Number(v))) return '—'
  return `${(Number(v) * 100).toFixed(digits)}%`
}

function num(v: number | null | undefined, digits = 1) {
  if (v == null || Number.isNaN(Number(v))) return '—'
  return Number(v).toFixed(digits)
}

function shortTime(iso?: string) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return iso.slice(0, 16)
    return d.toLocaleString('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return iso.slice(0, 16)
  }
}

function MetricBar({
  label,
  value,
  threshold,
  soft,
}: {
  label: string
  value?: number | null
  threshold?: number
  soft?: number
}) {
  const v = value == null ? 0 : Math.max(0, Math.min(1, Number(value)))
  const ok = threshold != null && value != null ? Number(value) >= threshold : null
  const softOk = soft != null && value != null ? Number(value) >= soft : null
  return (
    <div className="eval-metric-row">
      <div className="eval-metric-label">
        <span>{label}</span>
        <strong>{pct(value, 1)}</strong>
      </div>
      <div className="eval-bar-track" aria-hidden>
        <div className="eval-bar-fill" style={{ width: `${v * 100}%` }} />
        {threshold != null ? (
          <span className="eval-bar-mark sop" style={{ left: `${threshold * 100}%` }} title={`SOP ≥ ${pct(threshold)}`} />
        ) : null}
        {soft != null ? (
          <span className="eval-bar-mark soft" style={{ left: `${soft * 100}%` }} title={`soft ≥ ${pct(soft)}`} />
        ) : null}
      </div>
      <div className="eval-metric-flags">
        {ok != null ? (
          <span className={`eval-chip ${ok ? 'ok' : 'bad'}`}>SOP {ok ? '过' : '未过'}</span>
        ) : null}
        {softOk != null ? (
          <span className={`eval-chip ${softOk ? 'ok' : 'warn'}`}>soft {softOk ? '过' : '未过'}</span>
        ) : null}
      </div>
    </div>
  )
}

function ArmBars({ a, b, c }: { a?: number; b?: number; c?: number }) {
  const rows = [
    { key: 'A', label: 'A 纯 LLM', value: a },
    { key: 'B', label: 'B 仅检索', value: b },
    { key: 'C', label: 'C 完整图', value: c },
  ]
  return (
    <div className="eval-arm-list">
      {rows.map((r) => {
        const v = r.value == null ? 0 : Math.max(0, Math.min(1, Number(r.value)))
        return (
          <div key={r.key} className="eval-arm-row">
            <span className="eval-arm-label">{r.label}</span>
            <div className="eval-bar-track tall">
              <div className={`eval-bar-fill arm-${r.key}`} style={{ width: `${v * 100}%` }} />
            </div>
            <strong className="eval-arm-val">{pct(r.value, 1)}</strong>
          </div>
        )
      })}
    </div>
  )
}

function Sparkline({
  values,
  labels,
  color = 'var(--brand-mid)',
}: {
  values: Array<number | null | undefined>
  labels?: string[]
  color?: string
}) {
  const nums = values.map((v) => (v == null || Number.isNaN(Number(v)) ? null : Number(v)))
  const present = nums.filter((v): v is number => v != null)
  if (present.length < 2) {
    return <p className="muted eval-spark-empty">报告不足 2 份，暂无曲线（再跑几次评测即可）。</p>
  }
  const w = 320
  const h = 72
  const pad = 6
  const min = Math.min(...present, 0)
  const max = Math.max(...present, 1)
  const span = max - min || 1
  const pts = nums
    .map((v, i) => {
      if (v == null) return null
      const x = pad + (i / Math.max(nums.length - 1, 1)) * (w - pad * 2)
      const y = h - pad - ((v - min) / span) * (h - pad * 2)
      return `${x},${y}`
    })
    .filter(Boolean)
    .join(' ')
  const last = present[present.length - 1]
  return (
    <div className="eval-spark">
      <svg viewBox={`0 0 ${w} ${h}`} className="eval-spark-svg" role="img" aria-label="趋势">
        <polyline fill="none" stroke={color} strokeWidth="2.5" strokeLinejoin="round" points={pts} />
        {nums.map((v, i) => {
          if (v == null) return null
          const x = pad + (i / Math.max(nums.length - 1, 1)) * (w - pad * 2)
          const y = h - pad - ((v - min) / span) * (h - pad * 2)
          return <circle key={i} cx={x} cy={y} r="3" fill={color} />
        })}
      </svg>
      <div className="eval-spark-meta">
        <span className="muted">{labels?.[0] ? shortTime(labels[0]) : ''}</span>
        <strong>{pct(last, 1)}</strong>
        <span className="muted">{labels?.length ? shortTime(labels[labels.length - 1]) : ''}</span>
      </div>
    </div>
  )
}

export function EvalPage() {
  const [suite, setSuite] = useState<Suite>('all')
  const [showRaw, setShowRaw] = useState(false)
  const runStartedAtRef = useRef<string | null>(null)
  const runAbortRef = useRef<AbortController | null>(null)

  const latest = useQuery({
    queryKey: ['eval-report', suite],
    queryFn: () => api<EvalReport>(`/api/eval/report?suite=${suite}`),
    retry: false,
  })
  const history = useQuery({
    queryKey: ['eval-history', suite],
    queryFn: () => api<HistoryResp>(`/api/eval/history?suite=${suite}&limit=12`),
    retry: false,
  })
  const resilience = useQuery({
    queryKey: ['resilience-status'],
    queryFn: () => api<ResilienceStatus>('/api/resilience/status'),
    retry: false,
  })

  const run = useMutation({
    mutationFn: async () => {
      runAbortRef.current?.abort()
      const ac = new AbortController()
      runAbortRef.current = ac
      runStartedAtRef.current = new Date().toISOString()
      return api<EvalReport>('/api/eval/run', {
        method: 'POST',
        body: JSON.stringify({ suite, save: true }),
        signal: ac.signal,
      })
    },
    onSettled: () => {
      runAbortRef.current = null
      latest.refetch()
      history.refetch()
      resilience.refetch()
    },
  })

  const compressDemo = useMutation({
    mutationFn: () =>
      api<CompressDemo>('/api/resilience/compress/demo', {
        method: 'POST',
        body: '{}',
      }),
    onSuccess: () => resilience.refetch(),
  })

  // While POST /run is in flight, poll saved report — server may finish before the HTTP response
  // returns (long graph eval). Newer generated_at → treat as done and release the button.
  useEffect(() => {
    if (!run.isPending) return
    const tick = window.setInterval(() => {
      latest.refetch()
    }, 4000)
    return () => window.clearInterval(tick)
  }, [run.isPending, latest])

  useEffect(() => {
    if (!run.isPending) return
    const started = runStartedAtRef.current
    const generated = latest.data?.generated_at
    if (!started || !generated) return
    if (generated >= started && (latest.data?.agent || latest.data?.rag)) {
      runAbortRef.current?.abort()
      runAbortRef.current = null
      run.reset()
      void history.refetch()
      void resilience.refetch()
    }
    // Intentionally depend on report timestamp fields, not the whole mutation object.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run.isPending, latest.data?.generated_at, latest.data?.agent, latest.data?.rag])

  const report = run.data || latest.data
  const hasReport = Boolean(report && report.error !== 'no_reports' && (report.agent || report.rag))
  const runBusy = run.isPending
  const runErrorMessage =
    run.isError && run.error instanceof Error
      ? run.error.name === 'AbortError'
        ? null
        : isBackendUnavailable(run.error)
          ? run.error.message
          : run.error.message
      : run.isError
        ? '评测请求失败'
        : null

  const agent = report?.agent
  const rag = report?.rag
  const metrics = agent?.metrics || {}
  const toolCalls = agent?.cases?.length ?? 0
  const toolOk = agent?.cases?.filter((c) => c.C?.tool_ok).length ?? 0
  const ragHitsAvg = useMemo(() => {
    const hits = rag?.cases?.map((c) => Number(c.hits || 0)) || []
    if (!hits.length) return null
    return hits.reduce((a, b) => a + b, 0) / hits.length
  }, [rag])

  const cache = compressDemo.data?.cache || report?.compress_cache || resilience.data?.compress?.cache
  const points = history.data?.points || []
  const labels = points.map((p) => p.generated_at || p.filename || '')

  const overallPass =
    report?.agent?.pass === false || report?.rag?.pass === false
      ? false
      : report?.agent?.pass || report?.rag?.pass
        ? true
        : null

  return (
    <div className="page module-page eval-page module-console flex flex-col gap-5">
      <header className="eval-hero">
        <div className="eval-hero-text">
          <h1>评测面板</h1>
          <p>选择套件运行评测，查看 Agent / RAG 指标与压缩缓存。</p>
        </div>
        {overallPass != null ? (
          <span className={`eval-pass-badge ${overallPass ? 'ok' : 'bad'}`}>
            {overallPass ? '门槛通过' : '门槛未过'}
          </span>
        ) : null}
      </header>

      <div className="eval-step-rail" aria-label="评测步骤">
        <span className={suite ? 'on' : ''}>选套件</span>
        <span className={runBusy || report ? 'on' : ''}>跑评测</span>
        <span className={hasReport ? 'now' : ''}>看指标</span>
      </div>

      <section className="panel eval-run-panel">
        <h2>运行评测</h2>
        <div className="eval-toolbar">
          <label className="eval-field">
            <span>套件</span>
            <select
              value={suite}
              onChange={(e) => setSuite(e.target.value as Suite)}
              disabled={runBusy}
            >
              <option value="all">全部</option>
              <option value="agent">Agent</option>
              <option value="rag">RAG</option>
            </select>
          </label>
          <div className="eval-actions">
            <button
              type="button"
              className="eval-btn eval-btn-primary"
              onClick={() => run.mutate()}
              disabled={runBusy}
            >
              {runBusy ? '运行中…' : '开始评测'}
            </button>
            <button
              type="button"
              className="eval-btn eval-btn-secondary"
              onClick={() => compressDemo.mutate()}
              disabled={compressDemo.isPending || runBusy}
            >
              {compressDemo.isPending ? '压缩中…' : '压缩 Demo'}
            </button>
          </div>
        </div>
        {runBusy ? (
          <p className="eval-run-meta">
            评测进行中（全量可能需数分钟）。报告落盘后会自动刷新，无需重复点击。
          </p>
        ) : null}
        {runErrorMessage ? <p className="error">{runErrorMessage}</p> : null}
        {compressDemo.isError ? <p className="error">{(compressDemo.error as Error).message}</p> : null}
        {hasReport ? (
          <p className="eval-run-meta">
            最近报告 · {report?.suite || suite}
            {report?.generated_at ? ` · ${shortTime(report.generated_at)}` : ''}
            {history.data?.count != null ? ` · 历史 ${history.data.count} 份` : ''}
          </p>
        ) : !runBusy ? (
          <p className="eval-run-meta">暂无报告。点击「开始评测」生成；多跑几次可形成历史曲线。</p>
        ) : null}
      </section>

      {hasReport ? (
        <>
          <section className="panel">
            <h2>关键指标</h2>
            <div className="eval-kpi-grid">
              <div className="eval-kpi">
                <span className="eval-kpi-label">任务成功率 (C)</span>
                <strong>{pct(metrics.task_success_rate_C as number, 1)}</strong>
                <span className="muted">门槛 ≥ {pct(agent?.thresholds?.task_success_rate, 0)}</span>
              </div>
              <div className="eval-kpi">
                <span className="eval-kpi-label">工具调用准确率</span>
                <strong>{pct(metrics.tool_call_accuracy as number, 1)}</strong>
                <span className="muted">
                  {toolOk}/{toolCalls} 次成功 · 门槛 ≥ {pct(agent?.thresholds?.tool_call_accuracy, 0)}
                </span>
              </div>
              <div className="eval-kpi">
                <span className="eval-kpi-label">工具调用次数</span>
                <strong>{toolCalls || '—'}</strong>
                <span className="muted">本轮 cases × 全工具臂</span>
              </div>
              <div className="eval-kpi">
                <span className="eval-kpi-label">平均轮次</span>
                <strong>{num(metrics.avg_rounds as number, 1)}</strong>
                <span className="muted">熔断率 {pct(metrics.degraded_rate as number, 1)}</span>
              </div>
              <div className="eval-kpi">
                <span className="eval-kpi-label">延迟 P50</span>
                <strong>
                  {metrics.latency_p50_ms != null ? `${num(metrics.latency_p50_ms as number, 0)} ms` : '—'}
                </strong>
                <span className="muted">全工具臂</span>
              </div>
              <div className="eval-kpi">
                <span className="eval-kpi-label">RAG 命中均值</span>
                <strong>{ragHitsAvg != null ? num(ragHitsAvg, 1) : '—'}</strong>
                <span className="muted">每用例 retrieve top-k</span>
              </div>
            </div>
          </section>

          <div className="eval-split">
            <section className="panel">
              <h2>三档对照</h2>
              <p className="muted">
                {agent?.comparison?.note ||
                  '三档：A 纯LLM无工具 < B 仅检索 < C 完整图/工具；故障走真实熔断'}
              </p>
              <ArmBars
                a={agent?.comparison?.A ?? (metrics.task_success_rate_A as number)}
                b={agent?.comparison?.B ?? (metrics.task_success_rate_B as number)}
                c={agent?.comparison?.C ?? (metrics.task_success_rate_C as number)}
              />
              {(agent?.comparison?.A === 0 || metrics.task_success_rate_A === 0) && (
                <p className="muted" style={{ marginTop: 10, fontSize: 12 }}>
                  A=0% 属预期：纯 LLM 几乎无简历上下文，故意难出有效 issues；B/C 更高才说明 Agent
                  有增益。
                </p>
              )}
              <div className="eval-gate-row">
                {agent?.gates ? (
                  <>
                    <span className={`eval-chip ${agent.gates.task_success_ok ? 'ok' : 'bad'}`}>
                      任务成功率 {agent.gates.task_success_ok ? '过' : '未过'}
                    </span>
                    <span className={`eval-chip ${agent.gates.tool_accuracy_ok ? 'ok' : 'bad'}`}>
                      工具准确率 {agent.gates.tool_accuracy_ok ? '过' : '未过'}
                    </span>
                    {agent.gates.gain_ok != null ? (
                      <span className={`eval-chip ${agent.gates.gain_ok ? 'ok' : 'bad'}`}>
                        C−A 增益 {agent.gates.gain_ok ? '过' : '未过'}
                      </span>
                    ) : null}
                  </>
                ) : (
                  <span className="muted">本报告无 Agent 段</span>
                )}
              </div>
            </section>

            <section className="panel">
              <h2>RAG 四指标</h2>
              <p className="muted">
                {rag?.mode ? `模式 ${rag.mode}` : 'RAG'}
                {rag?.note ? ` · ${rag.note}` : ''}
              </p>
              {rag?.metrics ? (
                <>
                  <MetricBar
                    label="faithfulness"
                    value={rag.metrics.faithfulness}
                    threshold={rag.thresholds_sop?.faithfulness}
                    soft={rag.thresholds_soft?.faithfulness}
                  />
                  <MetricBar label="answer_relevancy" value={rag.metrics.answer_relevancy} />
                  <MetricBar label="context_precision" value={rag.metrics.context_precision} />
                  <MetricBar
                    label="context_recall"
                    value={rag.metrics.context_recall}
                    threshold={rag.thresholds_sop?.context_recall}
                    soft={rag.thresholds_soft?.context_recall}
                  />
                </>
              ) : (
                <p className="muted">本报告无 RAG 段</p>
              )}
            </section>
          </div>

          <div className="eval-split">
            <section className="panel">
              <h2>压缩比 · 缓存击中</h2>
              <div className="eval-kpi-grid compact">
                <div className="eval-kpi">
                  <span className="eval-kpi-label">目标压缩比</span>
                  <strong>{pct(resilience.data?.compress?.target_ratio, 0)}</strong>
                  <span className="muted">
                    阈值 {resilience.data?.compress?.threshold_chars ?? '—'} 字符
                  </span>
                </div>
                <div className="eval-kpi">
                  <span className="eval-kpi-label">Demo 压缩比</span>
                  <strong>
                    {compressDemo.data?.stats?.ratio != null
                      ? pct(compressDemo.data.stats.ratio, 1)
                      : '—'}
                  </strong>
                  <span className="muted">
                    {compressDemo.data?.stats
                      ? `${compressDemo.data.stats.raw_chars} → ${compressDemo.data.stats.compressed_chars} · ${
                          compressDemo.data.stats.compressed_by || ''
                        }`
                      : '点击上方「跑压缩 Demo」'}
                  </span>
                </div>
                <div className="eval-kpi">
                  <span className="eval-kpi-label">缓存击中率</span>
                  <strong>{cache?.hit_rate != null ? pct(cache.hit_rate, 1) : '—'}</strong>
                  <span className="muted">
                    hit {cache?.hits ?? 0} / miss {cache?.misses ?? 0}
                    {cache?.file_entries != null ? ` · 文件 ${cache.file_entries}` : ''}
                  </span>
                </div>
                <div className="eval-kpi">
                  <span className="eval-kpi-label">可逆取回</span>
                  <strong>
                    {compressDemo.data
                      ? compressDemo.data.retrieve_ok
                        ? '成功'
                        : '失败'
                      : '待测'}
                  </strong>
                  <span className="muted">
                    {compressDemo.data?.stats?.evidence_hash
                      ? `hash ${compressDemo.data.stats.evidence_hash.slice(0, 8)}…`
                      : cache?.note || '进程内计数'}
                  </span>
                </div>
              </div>
            </section>

            <section className="panel">
              <h2>历史曲线</h2>
              <p className="muted">扫描 data/eval/reports（最多 12 份，按时间）</p>
              <div className="eval-history-grid">
                <div>
                  <h4 className="struct-label">任务成功率 C</h4>
                  <Sparkline values={points.map((p) => p.task_success_rate_C)} labels={labels} />
                </div>
                <div>
                  <h4 className="struct-label">工具准确率</h4>
                  <Sparkline
                    values={points.map((p) => p.tool_call_accuracy)}
                    labels={labels}
                    color="var(--ember)"
                  />
                </div>
                <div>
                  <h4 className="struct-label">faithfulness</h4>
                  <Sparkline
                    values={points.map((p) => p.faithfulness)}
                    labels={labels}
                    color="#2a6f97"
                  />
                </div>
                <div>
                  <h4 className="struct-label">context_recall</h4>
                  <Sparkline
                    values={points.map((p) => p.context_recall)}
                    labels={labels}
                    color="#6b5b95"
                  />
                </div>
              </div>
            </section>
          </div>

          <section className="panel">
            <div className="eval-raw-head">
              <h2>报告明细</h2>
              <button
                type="button"
                className="eval-btn eval-btn-quiet"
                onClick={() => setShowRaw((v) => !v)}
              >
                {showRaw ? '收起 JSON' : '展开 JSON'}
              </button>
            </div>
            {showRaw ? <pre className="code-block">{JSON.stringify(report, null, 2)}</pre> : null}
            {!showRaw && agent?.cases?.length ? (
              <div className="eval-case-table-wrap">
                <table className="eval-case-table">
                  <thead>
                    <tr>
                      <th>用例</th>
                      <th>A</th>
                      <th>B</th>
                      <th>C / 工具</th>
                      <th>延迟</th>
                    </tr>
                  </thead>
                  <tbody>
                    {agent.cases.map((c, i) => (
                      <tr key={c.id || `case-${i}`}>
                        <td>{c.id || '—'}</td>
                        <td>{c.A?.ok ? '✓' : '✗'}</td>
                        <td>{c.B?.ok ? '✓' : '✗'}</td>
                        <td>
                          {c.C?.ok ? '✓' : '✗'} / {c.C?.tool_ok ? 'ok' : 'fail'}
                        </td>
                        <td>{c.C?.latency_ms != null ? `${Math.round(c.C.latency_ms)}ms` : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </section>
        </>
      ) : null}
    </div>
  )
}
