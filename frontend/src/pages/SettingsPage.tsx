import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, setToken } from '../api/client'
import { clearModuleSession } from '../lib/sessionContext'

type ToolModel = {
  tool: string
  usage: string
  model: string
  uses_llm: boolean
}

type LlmStatus = {
  enabled: boolean
  has_key: boolean
  provider?: string
  model?: string
  base_url?: string
  api_key_masked?: string
  rag_provider?: string
  checkpoint_provider?: string
  tool_models?: ToolModel[]
  degraded?: boolean
  degraded_reason?: string | null
  allow_service_fallback?: boolean
  embedding_mode?: string
  rerank_mode?: string
}

type Resilience = {
  tool_timeout_sec?: number
  tool_retry_max?: number
  tool_retry_base_delay_sec?: number
  circuit?: { fail_threshold?: number; window_sec?: number; open_sec?: number; backend?: string }
  compress?: { threshold_chars?: number; target_ratio?: number; cache_ttl_sec?: number; mode?: string }
  rag?: { embedding_mode?: string; rerank_mode?: string; offline_defaults?: boolean }
  fallback?: { allow_service_fallback?: boolean }
  llm_enabled?: boolean
}

type Health = { status: string; postgres: boolean; redis: boolean }

export function SettingsPage() {
  const nav = useNavigate()
  const qc = useQueryClient()
  const [model, setModel] = useState('deepseek-flash')
  const [baseUrl, setBaseUrl] = useState('https://api.deepseek.com')
  const [apiKey, setApiKey] = useState('')
  const [persist, setPersist] = useState(true)

  const llm = useQuery({
    queryKey: ['llm-status'],
    queryFn: () => api<LlmStatus>('/api/llm/status'),
  })
  const resilience = useQuery({
    queryKey: ['resilience'],
    queryFn: () => api<Resilience>('/api/resilience/status'),
    retry: false,
  })
  const health = useQuery({
    queryKey: ['health'],
    queryFn: () => api<Health>('/api/health'),
    retry: false,
  })

  useEffect(() => {
    if (!llm.data) return
    if (llm.data.model) setModel(llm.data.model)
    if (llm.data.base_url) setBaseUrl(llm.data.base_url)
  }, [llm.data])

  const saveMut = useMutation({
    mutationFn: async () =>
      api<LlmStatus>('/api/llm/config', {
        method: 'PUT',
        body: JSON.stringify({
          model: model.trim() || null,
          base_url: baseUrl.trim() || null,
          api_key: apiKey.trim() ? apiKey.trim() : null,
          persist,
        }),
      }),
    onSuccess: (data) => {
      setApiKey('')
      qc.setQueryData(['llm-status'], data)
      qc.invalidateQueries({ queryKey: ['llm-status'] })
    },
  })

  function onSave(e: FormEvent) {
    e.preventDefault()
    saveMut.mutate()
  }

  function onLogout() {
    clearModuleSession()
    setToken(null)
    qc.clear()
    nav('/login', { replace: true })
  }

  const clearWorkspace = useMutation({
    mutationFn: () =>
      api<{ ok: boolean; message?: string }>('/api/profile/workspace', { method: 'DELETE' }),
    onSuccess: () => {
      clearModuleSession()
      qc.invalidateQueries()
    },
  })

  const tools = llm.data?.tool_models || []

  return (
    <div className="page module-page">
      <div className="page-head">
        <div>
          <h1>设置</h1>
          <p>配置接入大模型、查看工具调用模型，并管理登录状态。</p>
        </div>
      </div>

      {llm.data?.degraded ? (
        <div className="degraded-banner" role="status">
          {llm.data.degraded_reason || '未配置 LLM，规则路径非 SOP 主路径'}
        </div>
      ) : null}

      <section className="panel">
        <h2>系统健康</h2>
        <ul className="todo-list">
          <li>
            总体：
            <strong>{health.data?.status || (health.isLoading ? '…' : '—')}</strong>
            {health.data?.postgres ? ' · Postgres 正常' : ' · Postgres 异常'}
            {health.data?.redis ? ' · Redis 正常' : ' · Redis 不可用'}
          </li>
          <li>
            LLM：{llm.data?.enabled ? '已启用' : '未配置'} · RAG embed{' '}
            {llm.data?.embedding_mode || resilience.data?.rag?.embedding_mode || '—'} / rerank{' '}
            {llm.data?.rerank_mode || resilience.data?.rag?.rerank_mode || '—'}
          </li>
          <li>
            图失败 service 兜底：
            {llm.data?.allow_service_fallback || resilience.data?.fallback?.allow_service_fallback
              ? '已开启（验收建议关闭）'
              : '关闭（默认）'}
          </li>
        </ul>
      </section>

      <form className="panel" onSubmit={onSave}>
        <h2>环境配置 · 大模型</h2>
        <div className="gap-controls label-3" style={{ marginBottom: 12 }}>
          <label>
            模型
            <input
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="deepseek-flash"
              list="llm-model-options"
            />
            <datalist id="llm-model-options">
              <option value="deepseek-flash" />
              <option value="deepseek-v4-pro" />
            </datalist>
          </label>
          <label>
            接口地址
            <input
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="https://api.deepseek.com"
            />
          </label>
          <label>
            API Key
            <input
              type="password"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={
                llm.data?.has_key
                  ? `已配置 ${llm.data.api_key_masked || ''}（留空则不改）`
                  : '粘贴 API Key'
              }
              autoComplete="off"
            />
          </label>
        </div>
        <label className="muted" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <input type="checkbox" checked={persist} onChange={(e) => setPersist(e.target.checked)} />
          同时写入后端 `.env`（重启后仍生效）
        </label>
        <div className="row-between" style={{ marginTop: 12 }}>
          <span className="muted">
            当前：{llm.data?.has_key ? '已启用' : '未配置（规则降级）'} · {llm.data?.model || '—'}
          </span>
          <button type="submit" disabled={saveMut.isPending}>
            {saveMut.isPending ? '保存中…' : '保存配置'}
          </button>
        </div>
        {saveMut.isError && <p className="error">{(saveMut.error as Error).message}</p>}
        {saveMut.isSuccess && <p className="muted">已更新运行中配置。</p>}
      </form>

      <section className="panel">
        <h2>当前工具调用模型</h2>
        <p className="muted" style={{ marginBottom: 10 }}>
          有 Key 时下列工具走同一聊天模型；无 Key 时降级为规则实现。
        </p>
        {!tools.length ? (
          <p className="muted">加载中…</p>
        ) : (
          <ul className="issue-list">
            {tools.map((t) => (
              <li key={t.tool} className="issue-item">
                <div className="issue-meta">
                  <strong className="issue-type">{t.tool}</strong>
                  <span className="issue-section">{t.uses_llm ? t.model : 'rules'}</span>
                </div>
                <p className="issue-detail">{t.usage}</p>
              </li>
            ))}
          </ul>
        )}
      </section>

      <div className="panel-grid">
        <section className="panel">
          <h2>运行信息</h2>
          <ul className="todo-list">
            <li>Provider：{llm.data?.provider || '—'}</li>
            <li>RAG：{llm.data?.rag_provider || '—'}</li>
            <li>Checkpoint：{llm.data?.checkpoint_provider || '—'}</li>
          </ul>
        </section>
        <section className="panel">
          <h2>容错与压缩</h2>
          {resilience.isError ? (
            <p className="muted">暂无 resilience 接口数据。</p>
          ) : (
            <ul className="todo-list">
              <li>工具超时：{resilience.data?.tool_timeout_sec ?? '—'}s</li>
              <li>工具重试：{resilience.data?.tool_retry_max ?? '—'} 次</li>
              <li>
                熔断：失败 {resilience.data?.circuit?.fail_threshold ?? '—'} 次 /
                {resilience.data?.circuit?.window_sec ?? '—'}s 窗口
              </li>
              <li>压缩阈值：{resilience.data?.compress?.threshold_chars ?? '—'} 字</li>
            </ul>
          )}
        </section>
      </div>

      <section className="panel">
        <h2>清空业务数据</h2>
        <p className="muted" style={{ marginBottom: 12 }}>
          删除本账号的简历、岗位、历史会话与历史面试；投递跟踪与档案偏好保留。同时清除浏览器内匹配缓存。
        </p>
        <div className="row-between">
          <span className="muted">不可恢复，请确认后再操作</span>
          <button
            type="button"
            className="ghost"
            disabled={clearWorkspace.isPending}
            onClick={() => {
              if (
                window.confirm(
                  '确认清空简历、岗位、历史会话与历史面试？投递跟踪与登录账号不会删除。',
                )
              ) {
                clearWorkspace.mutate()
              }
            }}
          >
            {clearWorkspace.isPending ? '清空中…' : '清空工作区'}
          </button>
        </div>
        {clearWorkspace.isError ? <p className="error">{(clearWorkspace.error as Error).message}</p> : null}
        {clearWorkspace.isSuccess ? (
          <p className="muted">{(clearWorkspace.data as { message?: string })?.message || '已清空'}</p>
        ) : null}
      </section>

      <section className="panel">
        <h2>账户</h2>
        <div className="row-between">
          <span className="muted">退出后返回登录页，可重新注册或登录。</span>
          <button type="button" className="ghost" onClick={onLogout}>
            登出
          </button>
        </div>
      </section>
    </div>
  )
}
