import type { ReactNode } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { getToken } from './api/client'
import { AppShell } from './components/AppShell'
import { ShellLayoutProvider } from './components/ShellLayoutContext'
import { ApplicationPage } from './pages/ApplicationPage'
import { EvalPage } from './pages/EvalPage'
import { GapPage } from './pages/GapPage'
import { InterviewPage } from './pages/InterviewPage'
import { JdPage } from './pages/JdPage'
import { JdQuestionsPage } from './pages/JdQuestionsPage'
import { LoginPage } from './pages/LoginPage'
import { ProfilePage } from './pages/ProfilePage'
import { RegisterPage } from './pages/RegisterPage'
import { ResumePage } from './pages/ResumePage'
import { SalaryPage } from './pages/SalaryPage'
import { SettingsPage } from './pages/SettingsPage'
import { WorkbenchPage } from './pages/WorkbenchPage'

function RequireAuth({ children }: { children: ReactNode }) {
  if (!getToken()) return <Navigate to="/login" replace />
  return (
    <ShellLayoutProvider>
      <AppShell>{children}</AppShell>
    </ShellLayoutProvider>
  )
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
        path="/jd/questions"
        element={
          <RequireAuth>
            <JdQuestionsPage />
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
      <Route
        path="/salary"
        element={
          <RequireAuth>
            <SalaryPage />
          </RequireAuth>
        }
      />
      <Route
        path="/application"
        element={
          <RequireAuth>
            <ApplicationPage />
          </RequireAuth>
        }
      />
      <Route
        path="/profile"
        element={
          <RequireAuth>
            <ProfilePage />
          </RequireAuth>
        }
      />
      <Route
        path="/eval"
        element={
          <RequireAuth>
            <EvalPage />
          </RequireAuth>
        }
      />
      <Route
        path="/settings"
        element={
          <RequireAuth>
            <SettingsPage />
          </RequireAuth>
        }
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
