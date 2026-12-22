import { useState } from 'react'
import type { FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'

const STATUS_OPTS = [
  { value: 'applied', label: '已投' },
  { value: 'viewed', label: '已读' },
  { value: 'interview', label: '面试' },
  { value: 'offer', label: 'Offer' },
  { value: 'rejected', label: '挂' },
  { value: 'withdrawn', label: '撤回' },
]

type AppItem = {
  id: string
  company: string
  role: string
  direction: string
  status: string
  note?: string | null
  updated_at?: string
}

type ListResp = {
  items: AppItem[]
  stats: { total: number; by_status: Record<string, number> }
}

const labelOf = (s: string) => STATUS_OPTS.find((x) => x.value === s)?.label || s

export function ApplicationPage() {
  const qc = useQueryClient()
  const [filter, setFilter] = useState('')
  const [company, setCompany] = useState('')
  const [role, setRole] = useState('')
  const [direction, setDirection] = useState('后端')
  const [status, setStatus] = useState('applied')
  const [note, setNote] = useState('')

  const list = useQuery({
    queryKey: ['applications', filter],
    queryFn: () => {
      const qs = filter ? `?status=${filter}` : ''
      return api<ListResp>(`/api/application/list${qs}`)
    },
  })

  const createMut = useMutation({
    mutationFn: () =>
      api<AppItem>('/api/application', {
        method: 'POST',
        body: JSON.stringify({ company, role, direction, status, note: note || null }),
      }),
    onSuccess: () => {
      setCompany('')
      setRole('')
      setNote('')
      qc.invalidateQueries({ queryKey: ['applications'] })
      qc.invalidateQueries({ queryKey: ['profile'] })
    },
  })

  const patchMut = useMutation({
    mutationFn: ({ id, next }: { id: string; next: string }) =>
      api<AppItem>(`/api/application/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: next }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['applications'] })
      qc.invalidateQueries({ queryKey: ['profile'] })
    },
  })

  function onCreate(e: FormEvent) {
    e.preventDefault()
    if (!company.trim() || !role.trim()) return
    createMut.mutate()
  }

  const stats = list.data?.stats?.by_status || {}

  return (
    <div className="page module-page">
      <div className="page-head">
        <div>
          <h1>投递跟踪</h1>
          <p>记录投递进展，跟踪各状态数量。</p>
        </div>
      </div>

      <div className="app-status-band">
        {STATUS_OPTS.map((s) => (
          <div key={s.value} className="salary-cell">
            <span className="muted">{s.label}</span>
            <strong>{stats[s.value] || 0}</strong>
          </div>
        ))}
      </div>

      <form className="panel" onSubmit={onCreate}>
        <h2>登记投递</h2>
        <div className="gap-controls label-3" style={{ marginBottom: 12 }}>
          <label>
            公司
            <input value={company} onChange={(e) => setCompany(e.target.value)} required />
          </label>
          <label>
            岗位
            <input value={role} onChange={(e) => setRole(e.target.value)} required />
          </label>
          <label>
            方向
            <input value={direction} onChange={(e) => setDirection(e.target.value)} />
          </label>
        </div>
        <div className="match-toolbar match-toolbar-compact">
          <label className="match-toolbar-field match-toolbar-resume">
            <span className="muted">状态</span>
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              {STATUS_OPTS.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </select>
          </label>
          <label className="match-toolbar-field" style={{ flex: '1 1 200px' }}>
            <span className="muted">备注</span>
            <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="可选" />
          </label>
          <button type="submit" className="resume-nav-btn solid" disabled={createMut.isPending}>
            {createMut.isPending ? '保存中…' : '添加'}
          </button>
        </div>
        {createMut.isError && <p className="error">{(createMut.error as Error).message}</p>}
      </form>

      <section className="panel">
        <div className="row-between">
          <h2>投递列表</h2>
          <select
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            style={{ width: 140, padding: '8px 10px', borderRadius: 10, border: '1px solid var(--line)' }}
          >
            <option value="">全部状态</option>
            {STATUS_OPTS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </div>
        {!list.data?.items?.length && <p className="muted">还没有投递记录，先添加一条吧。</p>}
        <ul className="issue-list">
          {(list.data?.items || []).map((item) => (
            <li key={item.id} className="issue-item" style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: 12 }}>
              <div>
                <strong>
                  {item.company} · {item.role}
                </strong>
                <p className="issue-detail" style={{ marginTop: 4 }}>
                  {item.direction} · {labelOf(item.status)}
                  {item.note ? ` · ${item.note}` : ''}
                </p>
              </div>
              <select
                value={item.status}
                onChange={(e) => patchMut.mutate({ id: item.id, next: e.target.value })}
                style={{ padding: '8px 10px', borderRadius: 10, border: '1px solid var(--line)', alignSelf: 'center' }}
              >
                {STATUS_OPTS.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
