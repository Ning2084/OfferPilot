import { useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import {
  hydrateSelectionFromWorkspace,
  type WorkspaceState,
} from './sessionContext'

export function useWorkspace(enabled = true) {
  const q = useQuery({
    queryKey: ['workspace'],
    queryFn: () => api<WorkspaceState>('/api/meta/workspace'),
    enabled,
    staleTime: 15_000,
  })

  useEffect(() => {
    if (q.data) hydrateSelectionFromWorkspace(q.data)
  }, [q.data])

  return q
}
