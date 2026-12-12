import type { ReactNode } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { getToken } from './api/client'
import { GapPage } from './pages/GapPage'
import { InterviewPage } from './pages/InterviewPage'
import { JdPage } from './pages/JdPage'
import { LoginPage } from './pages/LoginPage'
import { RegisterPage } from './pages/RegisterPage'
import { ResumePage } from './pages/ResumePage'
import { WorkbenchPage } from './pages/WorkbenchPage'

function RequireAuth({ children }: { children: ReactNode }) {
  if (!getToken()) return <Navigate to="/login" replace />
  return children
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route
        path="/"
        element={
          <RequireAuth>
            <WorkbenchPage />
          </RequireAuth>
        }
      />
      <Route
        path="/resume"
        element={
          <RequireAuth>
            <ResumePage />
          </RequireAuth>
        }
      />
      <Route
        path="/jd"
        element={
          <RequireAuth>
            <JdPage />
          </RequireAuth>
        }
      />
      <Route
        path="/gap"
        element={
          <RequireAuth>
            <GapPage />
          </RequireAuth>
        }
      />
      <Route
        path="/interview"
        element={
          <RequireAuth>
            <InterviewPage />
          </RequireAuth>
        }
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
