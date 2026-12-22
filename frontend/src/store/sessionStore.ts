import { create } from 'zustand'

/** Client UI session state (SOP: Zustand for stream buffer / panel toggles). */
type SessionState = {
  activeThreadId: string | null
  streamBuffer: string
  panelOpen: boolean
  lastInterrupt: { type?: string; message?: string; thread_id?: string } | null
  setActiveThreadId: (id: string | null) => void
  appendStream: (chunk: string) => void
  resetStream: () => void
  setPanelOpen: (open: boolean) => void
  setLastInterrupt: (v: SessionState['lastInterrupt']) => void
}

export const useSessionStore = create<SessionState>((set) => ({
  activeThreadId: null,
  streamBuffer: '',
  panelOpen: true,
  lastInterrupt: null,
  setActiveThreadId: (id) => set({ activeThreadId: id }),
  appendStream: (chunk) =>
    set((s) => ({
      streamBuffer: s.streamBuffer.length > 12000 ? s.streamBuffer.slice(-8000) + chunk : s.streamBuffer + chunk,
    })),
  resetStream: () => set({ streamBuffer: '' }),
  setPanelOpen: (open) => set({ panelOpen: open }),
  setLastInterrupt: (v) => set({ lastInterrupt: v }),
}))
