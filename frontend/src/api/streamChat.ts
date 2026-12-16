import { getToken, setToken } from './client'
import { useSessionStore } from '../store/sessionStore'

export type StreamHandlers = {
  onNode?: (node: string) => void
  onTool?: (tool: string, ok: boolean) => void
  onRetrieval?: (hits: number, provider?: string) => void
  onDegraded?: (reason?: string) => void
  onCompression?: (payload: Record<string, unknown>) => void
  onInterrupt?: (payload: Record<string, unknown>) => void
  onToken?: (text: string) => void
  onError?: (message: string) => void
  onDone?: (payload: {
    answer?: string
    trace?: unknown[]
    thread_id?: string
    checkpoint?: string
    pending_rewrite?: boolean
  }) => void
}

/** SSE frames may use LF or CRLF; never discard the trailing buffer. */
export function parseSseBuffer(buffer: string): { frames: string[]; rest: string } {
  const normalized = buffer.replace(/\r\n/g, '\n').replace(/\r/g, '\n')
  const parts = normalized.split('\n\n')
  const rest = parts.pop() || ''
  return { frames: parts.filter((p) => p.trim().length > 0), rest }
}

export function parseSseFrame(chunk: string): { event: string; data: string } {
  const lines = chunk.split('\n')
  let event = 'message'
  let data = ''
  for (const line of lines) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    if (line.startsWith('data:')) {
      const payload = line.slice(5)
      data += payload.startsWith(' ') ? payload.slice(1) : payload
    }
  }
  return { event, data }
}

export async function streamChat(
  body: Record<string, unknown>,
  handlers: StreamHandlers = {},
  path = '/api/chat/stream',
): Promise<{ answer: string; threadId?: string }> {
  const res = await fetch(path, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${getToken()}`,
    },
    body: JSON.stringify(body),
  })
  if (!res.ok || !res.body) {
    let message = '对话失败'
    try {
      const err = await res.json()
      message = err?.detail?.message || err?.detail || message
    } catch {
      /* ignore */
    }
    if (res.status === 401) {
      setToken(null)
      if (typeof window !== 'undefined') window.location.href = '/login'
      throw new Error('登录已失效，请重新登录')
    }
    throw new Error(typeof message === 'string' ? message : '对话失败')
  }

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let answer = ''
  let threadId: string | undefined
  let streamError: string | undefined
  const session = useSessionStore.getState()
  session.resetStream()

  const handleFrame = (chunk: string) => {
    const { event, data } = parseSseFrame(chunk)
    if (!data) return
    try {
      const payload = JSON.parse(data)
      if (event === 'node_start' && payload.node) handlers.onNode?.(String(payload.node))
      if (event === 'tool_call') handlers.onTool?.(String(payload.tool || ''), !!payload.ok)
      if (event === 'retrieval')
        handlers.onRetrieval?.(Number(payload.hits || 0), payload.provider)
      if (event === 'degraded') handlers.onDegraded?.(payload.reason)
      if (event === 'compression') handlers.onCompression?.(payload)
      if (event === 'interrupt') {
        handlers.onInterrupt?.(payload)
        useSessionStore.getState().setLastInterrupt({
          type: payload.type,
          message: payload.message,
          thread_id: payload.thread_id,
        })
      }
      if (event === 'token') {
        const t = payload.text || ''
        answer += t
        useSessionStore.getState().appendStream(t)
        handlers.onToken?.(t)
      }
      if (event === 'error') {
        streamError = String(payload.message || payload.detail || '对话执行失败')
        handlers.onError?.(streamError)
      }
      if (event === 'done') {
        if (payload.answer) answer = payload.answer
        threadId = payload.thread_id
        if (threadId) useSessionStore.getState().setActiveThreadId(String(threadId))
        handlers.onDone?.(payload)
      }
    } catch {
      /* ignore partial JSON */
    }
  }

  while (true) {
    const { done, value } = await reader.read()
    if (done) {
      buffer += decoder.decode()
      break
    }
    buffer += decoder.decode(value, { stream: true })
    const { frames, rest } = parseSseBuffer(buffer)
    buffer = rest
    for (const frame of frames) handleFrame(frame)
  }
  // flush trailing frame(s) after stream ends
  if (buffer.trim()) {
    const { frames, rest } = parseSseBuffer(buffer + '\n\n')
    for (const frame of frames) handleFrame(frame)
    if (rest.trim()) handleFrame(rest)
  }

  if (streamError && !answer) {
    throw new Error(streamError)
  }
  return { answer, threadId }
}
