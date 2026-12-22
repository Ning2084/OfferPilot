import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Link, useNavigate } from 'react-router-dom'
import { api, GATEWAY_HINT, isBackendUnavailable, setToken, waitForBackend } from '../api/client'
import { registerSchema, type RegisterValues } from '../lib/authSchema'
import { useSessionStore } from '../store/sessionStore'

export function RegisterPage() {
  const nav = useNavigate()
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const resetStream = useSessionStore((s) => s.resetStream)
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { username: '', email: '', password: '' },
  })

  async function registerOnce(values: RegisterValues) {
    const res = await api<{ access_token: string }>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify(values),
    })
    setToken(res.access_token)
    resetStream()
    nav('/')
  }

  async function onSubmit(values: RegisterValues) {
    setError('')
    setStatus('')
    try {
      await registerOnce(values)
    } catch (err) {
      if (!isBackendUnavailable(err)) {
        setError(err instanceof Error ? err.message : '注册失败')
        return
      }
      setStatus('后端正在启动，请稍候…')
      const ok = await waitForBackend({
        timeoutMs: 90_000,
        onTick: (ms) => setStatus(`后端正在启动，请稍候…已等待 ${Math.max(1, Math.round(ms / 1000))}s`),
      })
      if (!ok) {
        setStatus('')
        setError(GATEWAY_HINT)
        return
      }
      setStatus('后端已就绪，正在注册…')
      try {
        await registerOnce(values)
      } catch (err2) {
        setStatus('')
        setError(err2 instanceof Error ? err2.message : '注册失败')
      }
    }
  }

  return (
    <div className="auth-page">
      <section className="auth-showcase">
        <div className="shell-brand" style={{ color: '#fff' }}>
          <span className="shell-logo" aria-hidden />
          <div>
            <strong style={{ color: '#fff' }}>OfferPilot</strong>
            <span style={{ color: 'rgba(238,247,244,0.75)' }}>求职陪跑</span>
          </div>
        </div>
        <h1>开始你的陪跑</h1>
        <p>注册后即可上传简历、匹配岗位，并把进展沉淀成个人画像。</p>
        <ul>
          <li>私人空间，只服务你的求职目标</li>
          <li>模块可单独使用，也可按路径推进</li>
          <li>随时回看匹配、面试与谈薪准备</li>
        </ul>
      </section>
      <div className="auth-form-wrap">
        <form className="auth-card space-y-3" onSubmit={handleSubmit(onSubmit)}>
          <h1>创建账户</h1>
          <p className="muted">填写基础信息，马上进入工作台。</p>
          <label>
            用户名
            <input autoComplete="username" {...register('username')} />
            {errors.username ? <span className="error text-sm">{errors.username.message}</span> : null}
          </label>
          <label>
            邮箱
            <input type="email" autoComplete="email" {...register('email')} />
            {errors.email ? <span className="error text-sm">{errors.email.message}</span> : null}
          </label>
          <label>
            密码
            <input type="password" autoComplete="new-password" {...register('password')} />
            {errors.password ? <span className="error text-sm">{errors.password.message}</span> : null}
          </label>
          {status ? <p className="muted">{status}</p> : null}
          {error ? <div className="error">{error}</div> : null}
          <button type="submit" disabled={isSubmitting} className="w-full">
            {isSubmitting ? (status ? '等待后端…' : '提交中…') : '注册'}
          </button>
          <p className="muted">
            已有账号？<Link to="/login">登录</Link>
          </p>
        </form>
      </div>
    </div>
  )
}
