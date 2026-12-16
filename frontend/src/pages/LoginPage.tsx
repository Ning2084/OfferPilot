import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, setToken } from '../api/client'
import { loginSchema, type LoginValues } from '../lib/authSchema'
import { useSessionStore } from '../store/sessionStore'

export function LoginPage() {
  const nav = useNavigate()
  const [params] = useSearchParams()
  const [error, setError] = useState('')
  const resetStream = useSessionStore((s) => s.resetStream)
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: '', password: '' },
  })

  async function onSubmit(values: LoginValues) {
    setError('')
    try {
      const res = await api<{ access_token: string }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify(values),
      })
      setToken(res.access_token)
      resetStream()
      const next = params.get('next')
      nav(next && next.startsWith('/') ? next : '/')
    } catch (err) {
      setError(err instanceof Error ? err.message : '登录失败')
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
        <h1>把求职准备做成一条清晰路径</h1>
        <p>从简历到谈薪，帮你看清差距、练好表达、谈好数字。</p>
        <ul>
          <li>对照目标岗位，找出真正缺口</li>
          <li>按岗位练习面试，拿到可执行复盘</li>
          <li>测算合理区间，准备谈薪话术</li>
        </ul>
      </section>
      <div className="auth-form-wrap">
        <form className="auth-card space-y-3" onSubmit={handleSubmit(onSubmit)}>
          <h1>欢迎回来</h1>
          <p className="muted">登录后继续你的求职准备。</p>
          <label>
            邮箱
            <input type="email" autoComplete="email" {...register('email')} />
            {errors.email ? <span className="error text-sm">{errors.email.message}</span> : null}
          </label>
          <label>
            密码
            <input type="password" autoComplete="current-password" {...register('password')} />
            {errors.password ? <span className="error text-sm">{errors.password.message}</span> : null}
          </label>
          {error ? <div className="error">{error}</div> : null}
          <button type="submit" disabled={isSubmitting} className="w-full">
            {isSubmitting ? '登录中…' : '登录'}
          </button>
          <p className="muted">
            还没有账号？<Link to="/register">注册</Link>
          </p>
        </form>
      </div>
    </div>
  )
}
