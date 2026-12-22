import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api, setToken } from '../api/client'
import { displayJobTitle } from '../lib/jobTitle'
import { clearModuleSession } from '../lib/sessionContext'
import { useWorkspace } from '../lib/useWorkspace'
import { useShellLayout } from './ShellLayoutContext'
import type { Profile, User } from '../types'

const NAV_MAIN: { to: string; label: string; end?: boolean }[] = [
  { to: '/', label: '工作台', end: true },
  { to: '/resume', label: '简历分析' },
  { to: '/jd', label: '岗位匹配' },
  { to: '/gap', label: '差距图谱' },
  { to: '/interview', label: '模拟面试' },
  { to: '/salary', label: '薪资测算' },
  { to: '/application', label: '投递跟踪' },
]

const NAV_EXTRA: { to: string; label: string }[] = [
  { to: '/profile', label: '我的档案' },
  { to: '/eval', label: '评测面板' },
  { to: '/settings', label: '设置' },
]

function profileCapsule(profile?: Profile, user?: User) {
  const p = profile?.payload || {}
  const roleRaw = typeof p.target_role === 'string' ? p.target_role : ''
  const role = roleRaw ? displayJobTitle(roleRaw, roleRaw) : ''
  const stack = Array.isArray(p.target_stack) ? (p.target_stack as string[]).slice(0, 2).join('/') : ''
  const ask = p.salary_ask != null ? `${p.salary_ask}K` : ''
  const city = typeof p.salary_city === 'string' ? p.salary_city : ''
  const bits = [role || stack || '求职中', city, ask].filter(Boolean)
  if (bits.length) return bits.join(' · ')
  return user?.username ? `${user.username} · 完善画像中` : '完善画像中'
}

export function AppShell({ children }: { children: ReactNode }) {
  const loc = useLocation()
  const nav = useNavigate()
  const { immersive } = useShellLayout()
  const [menuOpen, setMenuOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement | null>(null)
  const me = useQuery({
    queryKey: ['me'],
    queryFn: () => api<User>('/api/auth/me'),
    retry: false,
  })
  const profile = useQuery({
    queryKey: ['profile'],
    queryFn: () => api<Profile>('/api/profile'),
    retry: false,
    enabled: !!me.data,
  })
  // 登录后从 DB hydrate 模块选择，避免 session 旗标假锁死
  useWorkspace(!!me.data)
  const initial = (me.data?.username || 'U').slice(0, 1).toUpperCase()

  useEffect(() => {
    setMenuOpen(false)
  }, [loc.pathname])

  useEffect(() => {
    if (!menuOpen) return
    const onDoc = (e: MouseEvent) => {
      if (!menuRef.current?.contains(e.target as Node)) setMenuOpen(false)
    }
    document.addEventListener('mousedown', onDoc)
    return () => document.removeEventListener('mousedown', onDoc)
  }, [menuOpen])

  return (
    <div className={`app-shell${immersive ? ' immersive' : ''}`}>
      {!immersive ? (
        <header className="shell-top">
          <div className="shell-brand">
            <span className="shell-logo" aria-hidden />
            <div>
              <strong>OfferPilot</strong>
              <span>求职陪跑</span>
            </div>
          </div>
          <div className="shell-top-right">
            <div className="profile-capsule">{profileCapsule(profile.data, me.data)}</div>
            <div className="avatar-menu" ref={menuRef}>
              <button
                type="button"
                className="avatar-btn"
                title="账户菜单"
                aria-expanded={menuOpen}
                onClick={() => setMenuOpen((v) => !v)}
              >
                {initial}
              </button>
              {menuOpen ? (
                <div className="avatar-dropdown" role="menu">
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setMenuOpen(false)
                      nav('/profile')
                    }}
                  >
                    我的档案
                  </button>
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setMenuOpen(false)
                      nav('/settings')
                    }}
                  >
                    设置
                  </button>
                  <button
                    type="button"
                    role="menuitem"
                    className="danger"
                    onClick={() => {
                      setMenuOpen(false)
                      clearModuleSession()
                      setToken(null)
                      nav('/login', { replace: true })
                    }}
                  >
                    退出登录
                  </button>
                </div>
              ) : null}
            </div>
          </div>
        </header>
      ) : null}

      <div className="shell-body">
        {!immersive ? (
          <aside className="shell-nav" aria-label="主导航">
            <div className="nav-brand-mark">
              <span className="nav-brand-dot" aria-hidden />
              <span>模块导航</span>
            </div>
            <nav>
              {NAV_MAIN.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    `nav-item${isActive || (item.to !== '/' && loc.pathname.startsWith(item.to)) ? ' active' : ''}`
                  }
                >
                  {item.label}
                </NavLink>
              ))}
              <div className="nav-sep" aria-hidden />
              {NAV_EXTRA.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={({ isActive }) => `nav-item${isActive ? ' active' : ''}`}
                >
                  {item.label}
                </NavLink>
              ))}
            </nav>
            <p className="nav-foot">一步一步，拿到更好的 Offer</p>
          </aside>
        ) : null}
        <main className="shell-main">{children}</main>
      </div>
    </div>
  )
}
