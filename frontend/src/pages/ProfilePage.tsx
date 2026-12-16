import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { normalizeStage } from '../lib/profileDisplay'
import type { Profile, User } from '../types'

function formatMemTime(ts?: string | null) {
  if (!ts) return ''
  try {
    return new Date(ts).toLocaleString()
  } catch {
    return ''
  }
}

function skillsFromPayload(p: Record<string, unknown>): string {
  const skills = p.skills
  if (Array.isArray(skills)) {
    return skills.map(String).filter(Boolean).join('、')
  }
  if (skills && typeof skills === 'object') {
    return Object.keys(skills as Record<string, unknown>)
      .map((k) => k.trim())
      .filter(Boolean)
      .join('、')
  }
  if (Array.isArray(p.target_stack)) {
    return (p.target_stack as unknown[]).map(String).filter(Boolean).join('、')
  }
  return ''
}

export function ProfilePage() {
  const qc = useQueryClient()
  const me = useQuery({ queryKey: ['me'], queryFn: () => api<User>('/api/auth/me') })
  const profile = useQuery({ queryKey: ['profile'], queryFn: () => api<Profile>('/api/profile') })

  const [targetRole, setTargetRole] = useState('')
  const [city, setCity] = useState('')
  const [salaryAsk, setSalaryAsk] = useState('')
  const [years, setYears] = useState('')
  const [skills, setSkills] = useState('')
  const [stage, setStage] = useState('求职中')
  const [rejected, setRejected] = useState('')
  const [pending, setPending] = useState('')
  const [note, setNote] = useState('')

  useEffect(() => {
    const p = profile.data?.payload || {}
    const roles = Array.isArray(p.target_roles) ? (p.target_roles as string[]) : []
    setTargetRole(
      typeof p.target_role === 'string' && p.target_role
        ? p.target_role
        : roles[0] || '',
    )
    const locs = Array.isArray(p.location_pref) ? (p.location_pref as string[]) : []
    setCity(
      typeof p.salary_city === 'string' && p.salary_city
        ? p.salary_city
        : locs[0] || '',
    )
    const sal = p.salary_expect as { min?: number; max?: number } | undefined
    setSalaryAsk(
      p.salary_ask != null
        ? String(p.salary_ask)
        : sal?.max != null
          ? String(sal.max)
          : sal?.min != null
            ? String(sal.min)
            : '',
    )
    setYears(p.years != null ? String(p.years) : '')
    setSkills(skillsFromPayload(p as Record<string, unknown>))
    setStage(
      typeof p.stage === 'string' && p.stage
        ? normalizeStage(p.stage) || '求职中'
        : '求职中',
    )
    setRejected(
      Array.isArray(p.rejected_directions)
        ? (p.rejected_directions as string[]).join('、')
        : '',
    )
    setPending(Array.isArray(p.pending) ? (p.pending as string[]).join('、') : '')
    const cons = Array.isArray(p.constraints) ? (p.constraints as string[]) : []
    setNote(
      typeof p.preference_note === 'string' && p.preference_note
        ? p.preference_note
        : cons[0] || '',
    )
  }, [profile.data])

  const save = useMutation({
    mutationFn: () => {
      const skillList = skills
        .split(/[,，、]/)
        .map((s) => s.trim())
        .filter(Boolean)
      const skillMap = Object.fromEntries(skillList.map((s) => [s, '熟悉']))
      return api<Profile>('/api/profile', {
        method: 'PATCH',
        body: JSON.stringify({
          target_role: targetRole || null,
          target_roles: targetRole ? [targetRole] : [],
          salary_city: city || null,
          location_pref: city ? [city] : [],
          salary_ask: salaryAsk ? Number(salaryAsk) : null,
          salary_expect: salaryAsk
            ? { min: Number(salaryAsk), max: Number(salaryAsk), unit: 'K' }
            : null,
          years: years ? Number(years) : null,
          skills: skillMap,
          stage: stage || null,
          rejected_directions: rejected
            ? rejected.split(/[,，、]/).map((s) => s.trim()).filter(Boolean)
            : [],
          pending: pending
            ? pending.split(/[,，、]/).map((s) => s.trim()).filter(Boolean)
            : [],
          preference_note: note || null,
          constraints: note ? [note] : [],
        }),
      })
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['profile'] })
    },
  })

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    save.mutate()
  }

  const memories = profile.data?.memories || []

  return (
    <div className="page module-page profile-page">
      <div className="page-head">
        <div>
          <h1>我的档案</h1>
        </div>
      </div>

      <form className="panel profile-form-panel profile-form-wide" onSubmit={onSubmit}>
        <section className="profile-account">
          <h2>账号</h2>
          <div className="profile-account-row">
            <div className="profile-field profile-field-ro">
              <span className="profile-field-label">用户名</span>
              <p className="profile-field-value">{me.data?.username || '—'}</p>
            </div>
            <div className="profile-field profile-field-ro">
              <span className="profile-field-label">邮箱</span>
              <p className="profile-field-value" title="邮箱不可修改">
                {me.data?.email || '—'}
              </p>
              <em className="profile-field-hint">不可修改</em>
            </div>
          </div>
        </section>

        <section className="profile-edit-section">
          <h2>求职信息</h2>
          <div className="profile-fields-grid">
            <label className="profile-field">
              <span className="profile-field-label">目标岗位</span>
              <input
                value={targetRole}
                onChange={(e) => setTargetRole(e.target.value)}
                placeholder="如：Agent 开发工程师"
              />
            </label>
            <label className="profile-field">
              <span className="profile-field-label">意向城市</span>
              <input value={city} onChange={(e) => setCity(e.target.value)} placeholder="如：北京" />
            </label>
            <label className="profile-field">
              <span className="profile-field-label">期望薪资 (K)</span>
              <input
                value={salaryAsk}
                onChange={(e) => setSalaryAsk(e.target.value)}
                inputMode="numeric"
                placeholder="如：30"
              />
            </label>
            <label className="profile-field">
              <span className="profile-field-label">年限</span>
              <input
                value={years}
                onChange={(e) => setYears(e.target.value)}
                inputMode="decimal"
                placeholder="如：1"
              />
            </label>
            <label className="profile-field">
              <span className="profile-field-label">阶段</span>
              <input
                value={stage}
                onChange={(e) => setStage(e.target.value)}
                placeholder="求职中 / 面试中 / 校招"
              />
            </label>
            <label className="profile-field">
              <span className="profile-field-label">拒绝方向</span>
              <input
                value={rejected}
                onChange={(e) => setRejected(e.target.value)}
                placeholder="顿号分隔，如：测试开发、运维"
              />
            </label>
            <label className="profile-field profile-field-span">
              <span className="profile-field-label">技能</span>
              <input
                value={skills}
                onChange={(e) => setSkills(e.target.value)}
                placeholder="顿号分隔，如：Python、PyTorch、Docker"
              />
            </label>
            <label className="profile-field profile-field-span">
              <span className="profile-field-label">待办</span>
              <input
                value={pending}
                onChange={(e) => setPending(e.target.value)}
                placeholder="顿号分隔，如：改简历第 2 版、准备 A 公司二面"
              />
            </label>
            <label className="profile-field profile-field-span">
              <span className="profile-field-label">偏好 / 硬性约束</span>
              <textarea
                value={note}
                onChange={(e) => setNote(e.target.value)}
                rows={3}
                placeholder="如：接受加班、可接受远程、不接受大小周"
              />
            </label>
          </div>
        </section>

        <div className="profile-form-actions">
          <span className="muted">保存后同步到工作台画像</span>
          <button type="submit" disabled={save.isPending}>
            {save.isPending ? '保存中…' : '保存档案'}
          </button>
        </div>
        {save.isError ? <p className="error">{(save.error as Error).message}</p> : null}
        {save.isSuccess ? <p className="muted">已保存</p> : null}

        {memories.length > 0 ? (
          <div className="profile-memory-block">
            <h3>最近动态</h3>
            <ul className="match-recent-list profile-memory-list">
              {memories.slice(0, 6).map((m, i) => (
                <li key={`${m.kind}-${m.ts || i}`}>
                  <div className="match-recent-item profile-memory-card">
                    <span className="match-hist-line1">
                      <strong>{m.label || '动态'}</strong>
                      <em>{formatMemTime(m.ts)}</em>
                    </span>
                    <span className="match-hist-line2">{m.text}</span>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </form>
    </div>
  )
}
