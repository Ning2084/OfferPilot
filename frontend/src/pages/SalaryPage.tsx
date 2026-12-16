import { useState } from 'react'
import type { FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { api } from '../api/client'

type SalaryResult = {
  role: string
  city: string
  years?: number | null
  p25: number
  p50: number
  p75: number
  ask: number
  bands: { conservative: number; target: number; stretch: number }
  script: string[]
  currency: string
  sample_size: number
  degraded: boolean
  degraded_reason?: string | null
  warnings: string[]
  via?: string
}

export function SalaryPage() {
  const [role, setRole] = useState('后端工程师')
  const [city, setCity] = useState('上海')
  const [years, setYears] = useState('3')
  const [expect, setExpect] = useState('')
  const [level, setLevel] = useState('')
  const [result, setResult] = useState<SalaryResult | null>(null)

  const estimateMut = useMutation({
    mutationFn: async () => {
      const qs = new URLSearchParams({
        role,
        city,
        years: years || '3',
      })
      if (expect) qs.set('expect', expect)
      if (level) qs.set('level', level)
      return api<SalaryResult>(`/api/salary/estimate?${qs.toString()}`)
    },
    onSuccess: setResult,
  })

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    estimateMut.mutate()
  }

  return (
    <div className="page module-page">
      <div className="page-head">
        <div>
          <h1>薪资测算</h1>
          <p>估算合理区间，准备谈薪话术。结果需结合真实 offer 再校准。</p>
        </div>
      </div>

      {result?.degraded ? (
        <div className="degraded-banner" role="status">
          当前为降级模式：{result.degraded_reason || '规则/表估算'}
        </div>
      ) : null}

      <form className="panel" onSubmit={onSubmit}>
        <h2>测算条件</h2>
        <div className="gap-controls label-3" style={{ marginBottom: 12 }}>
          <label>
            岗位
            <input value={role} onChange={(e) => setRole(e.target.value)} />
          </label>
          <label>
            城市
            <select value={city} onChange={(e) => setCity(e.target.value)}>
              {['北京', '上海', '深圳', '杭州', '广州', '成都', '南京', '武汉', '西安', '苏州'].map(
                (c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ),
              )}
            </select>
          </label>
          <label>
            年限
            <input value={years} onChange={(e) => setYears(e.target.value)} inputMode="decimal" />
          </label>
        </div>
        <div className="match-toolbar match-toolbar-compact">
          <label className="match-toolbar-field match-toolbar-resume">
            <span className="muted">期望（K，可选）</span>
            <input value={expect} onChange={(e) => setExpect(e.target.value)} inputMode="decimal" />
          </label>
          <label className="match-toolbar-field match-toolbar-resume">
            <span className="muted">职级口径（可选）</span>
            <input
              value={level}
              onChange={(e) => setLevel(e.target.value)}
              placeholder="如 P6 / 高级"
            />
          </label>
          <button type="submit" className="resume-nav-btn solid" disabled={estimateMut.isPending}>
            {estimateMut.isPending ? '计算中…' : '开始测算'}
          </button>
        </div>
        {estimateMut.isError && <p className="error">{(estimateMut.error as Error).message}</p>}
        <p className="muted" style={{ marginTop: 10 }}>
          单位：税前月薪（K）。结果用于谈薪准备，请结合真实 offer 再校准。
        </p>
      </form>

      {!result && !estimateMut.isPending ? (
        <section className="panel">
          <p className="muted">填写岗位与城市后点击「开始测算」，这里会显示分位与谈薪话术。</p>
        </section>
      ) : null}

      {result && (
        <section className="panel">
          <div className="row-between">
            <h2>
              {result.city} · {result.role}
            </h2>
            <span className="muted">
              样本示意 n≈{result.sample_size} · {result.currency}
            </span>
          </div>
          {(result.warnings || []).length > 0 && (
            <div className="warn">
              {result.warnings.map((w) => (
                <div key={w}>{w}</div>
              ))}
            </div>
          )}
          <div className="salary-band">
            <div className="salary-cell">
              <span className="muted">P25</span>
              <strong>{result.p25}K</strong>
              <span className="muted">偏低分位</span>
            </div>
            <div className="salary-cell">
              <span className="muted">P50</span>
              <strong>{result.p50}K</strong>
              <span className="muted">市场中位</span>
            </div>
            <div className="salary-cell">
              <span className="muted">P75</span>
              <strong>{result.p75}K</strong>
              <span className="muted">偏高分位</span>
            </div>
          </div>
          <div className="salary-band">
            <div className="salary-cell">
              <span className="muted">保守</span>
              <strong>{result.bands.conservative}K</strong>
            </div>
            <div className="salary-cell ask">
              <span className="muted">建议要价</span>
              <strong>{result.ask}K</strong>
              <span className="muted">目标档 {result.bands.target}K</span>
            </div>
            <div className="salary-cell">
              <span className="muted">理想</span>
              <strong>{result.bands.stretch}K</strong>
            </div>
          </div>
          <h3>谈判话术</h3>
          <ol className="script-list">
            {result.script.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ol>
        </section>
      )}
    </div>
  )
}
