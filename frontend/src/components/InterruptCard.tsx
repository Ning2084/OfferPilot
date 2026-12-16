import { useState } from 'react'
import { api } from '../api/client'
import { useSessionStore } from '../store/sessionStore'

type Props = {
  onResolved?: (payload: Record<string, unknown>) => void
}

/** SOP interrupt → confirm / cancel via POST /api/chat/resume */
export function InterruptCard({ onResolved }: Props) {
  const interrupt = useSessionStore((s) => s.lastInterrupt)
  const clear = useSessionStore((s) => s.setLastInterrupt)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (!interrupt?.thread_id) return null

  async function resume(confirmed: boolean) {
    if (!interrupt?.thread_id || busy) return
    setBusy(true)
    setError(null)
    try {
      const out = await api<Record<string, unknown>>('/api/chat/resume', {
        method: 'POST',
        body: JSON.stringify({
          thread_id: interrupt.thread_id,
          confirmed,
        }),
      })
      clear(null)
      onResolved?.(out)
    } catch (e) {
      setError(e instanceof Error ? e.message : '确认失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="interrupt-card" role="alertdialog" aria-labelledby="interrupt-title">
      <h3 id="interrupt-title">需要你确认</h3>
      <p>{interrupt.message || `图中断：${interrupt.type || 'pending'}`}</p>
      {error ? <p className="error">{error}</p> : null}
      <div className="interrupt-actions">
        <button type="button" className="resume-nav-btn ghost" disabled={busy} onClick={() => resume(false)}>
          取消
        </button>
        <button type="button" className="resume-nav-btn solid" disabled={busy} onClick={() => resume(true)}>
          {busy ? '提交中…' : '确认继续'}
        </button>
      </div>
    </div>
  )
}
