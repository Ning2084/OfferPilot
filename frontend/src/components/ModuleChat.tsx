import { useEffect, useRef } from 'react'
import type { ChatBubble } from './ModuleConsole'

type Props = {
  title?: string
  messages: ChatBubble[]
  input: string
  onInput: (v: string) => void
  onSend: () => void
  streaming?: boolean
  disabled?: boolean
  placeholder?: string
  emptyHint?: string
}

/** Resume-style WeChat chat panel for module pages. */
export function ModuleChat({
  title = '继续追问',
  messages,
  input,
  onInput,
  onSend,
  streaming = false,
  disabled = false,
  placeholder = '输入消息…',
  emptyHint = '发送消息后，这里会显示你与 Agent 的对话。',
}: Props) {
  const endRef = useRef<HTMLDivElement | null>(null)
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, streaming])

  return (
    <section className="panel module-chat-section">
      <h2>{title}</h2>
      <div className="resume-chat-panel module-chat-panel">
        <div className="chat-bubbles resume-session-bubbles wx-chat">
          {messages.length === 0 && !streaming ? (
            <p className="muted wx-chat-empty">{emptyHint}</p>
          ) : (
            <>
              {messages.map((m, i) => (
                <div key={i} className={`bubble wx-bubble ${m.role}`}>
                  <div className="bubble-text">{m.text}</div>
                </div>
              ))}
              {streaming ? (
                <div className="bubble wx-bubble agent typing" aria-live="polite" aria-label="正在输入">
                  <div className="typing-dots" aria-hidden>
                    <span />
                    <span />
                    <span />
                  </div>
                </div>
              ) : null}
              <div ref={endRef} />
            </>
          )}
        </div>
        <div className="composer wx-composer">
          <input
            value={input}
            onChange={(e) => onInput(e.target.value)}
            placeholder={placeholder}
            disabled={streaming || disabled}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !streaming && !disabled) onSend()
            }}
          />
          <button
            type="button"
            className="resume-chat-submit"
            onClick={onSend}
            disabled={streaming || disabled || !input.trim()}
          >
            {streaming ? '…' : '发送'}
          </button>
        </div>
      </div>
    </section>
  )
}
