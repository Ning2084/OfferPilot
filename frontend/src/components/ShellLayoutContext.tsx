import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react'

type ShellLayoutCtx = {
  immersive: boolean
  setImmersive: (v: boolean) => void
}

const Ctx = createContext<ShellLayoutCtx>({
  immersive: false,
  setImmersive: () => undefined,
})

export function ShellLayoutProvider({ children }: { children: ReactNode }) {
  const [immersive, setImmersiveState] = useState(false)
  const setImmersive = useCallback((v: boolean) => setImmersiveState(v), [])
  const value = useMemo(() => ({ immersive, setImmersive }), [immersive, setImmersive])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useShellLayout() {
  return useContext(Ctx)
}
