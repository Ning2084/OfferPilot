import type { ReactNode } from 'react'
import { InterruptCard } from './InterruptCard'

export type ConsoleStep = { id: string; label: string }

export type ChatBubble = { role: 'user' | 'agent' | 'system'; text: string }

type Props = {
  title: string
  subtitle?: string
  steps: ConsoleStep[]
  activeStepId?: string
  doneStepIds?: string[]
  degradedReason?: string | null
  messages?: ChatBubble[]
  trace?: string[]
  contextLines?: string[]
  composer?: ReactNode
  children?: ReactNode
  railExtra?: ReactNode
  hideChat?: boolean
  hideRail?: boolean
  className?: string
}

export function ModuleConsole({
  title,
  subtitle,
  steps,
  activeStepId,
  doneStepIds = [],
  degradedReason,
  messages = [],
  trace = [],
  contextLines = [],
  composer,
  children,
  railExtra,
  hideChat = false,
  hideRail = false,
  className = '',
}: Props) {
  return (
    <div className={`page module-console flex flex-col gap-4 ${className}`.trim()}>
      <div className="page-head">
        <div>
          <h1 className="tracking-tight">{title}</h1>
          {subtitle ? <p className="text-[var(--ink-soft)]">{subtitle}</p> : null}
        </div>
        <div className="page-head-actions">
          <div className="step-rail" aria-label="模块步骤">
            {steps.map((s) => {
              const done = doneStepIds.includes(s.id)
              const now = s.id === activeStepId
              const cls = now ? 'now' : done ? 'on' : ''
              return (
                <span key={s.id} className={cls}>
                  {s.label}
                </span>
              )
            })}
          </div>
        </div>
      </div>

      {degradedReason ? (
        <div className="degraded-banner" role="status">
          当前为降级模式：{degradedReason}
        </div>
      ) : null}
      <InterruptCard />

      <div className={`console-grid ${hideRail || hideChat ? 'console-grid-wide' : ''}`}>
        <div className="console-main">
          <div className="console-workshop">{children}</div>
          {!hideChat ? (
            <section className="panel chat-panel console-chat module-chat-section">
              <h2>继续追问</h2>
              <div className="resume-chat-panel module-chat-panel">
                <div className="chat-bubbles resume-session-bubbles wx-chat">
                  {messages.length === 0 ? (
                    <p className="muted wx-chat-empty">发送消息后，这里会显示你与 Agent 的对话。</p>
                  ) : (
                    messages.map((m, i) => (
                      <div key={i} className={`bubble wx-bubble ${m.role}`}>
                        <div className="bubble-text">{m.text}</div>
                      </div>
                    ))
                  )}
                </div>
                {composer}
              </div>
            </section>
          ) : null}
        </div>

        {!hideRail ? (
          <aside className="console-rail">
            <div className="side-card">
              <h3>Trace</h3>
              {trace.length ? (
                <ol className="trace-list">
                  {trace.map((t, i) => (
                    <li key={`${t}-${i}`}>{t}</li>
                  ))}
                </ol>
              ) : (
                <p className="muted">节点与工具事件会显示在这里。</p>
              )}
            </div>
            <div className="side-card">
              <h3>Context</h3>
              {contextLines.length ? (
                <ul className="todo-list context-list">
                  {contextLines.map((c) => (
                    <li key={c}>{c}</li>
                  ))}
                </ul>
              ) : (
                <p className="muted">当前模块上下文摘要。</p>
              )}
            </div>
            {railExtra}
          </aside>
        ) : null}
      </div>
    </div>
  )
}
