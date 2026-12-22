import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { profileFactLines } from '../lib/profileDisplay'
import { useWorkspace } from '../lib/useWorkspace'
import type { Profile } from '../types'

type SessionItem = {
  thread_id: string
  status: string
  created_at?: string | null
  preview?: string
}

type InterviewListItem = { interview_id: string; status: string }
type AppList = { stats?: { total?: number } }

const moduleDefs = [
  { to: '/resume', title: '简历分析', desc: '上传简历，看清表达短板与可改进点', icon: '简历', key: 'resume' },
  { to: '/jd', title: '岗位匹配', desc: '对照目标岗位，给出匹配度与缺口', icon: '岗位', key: 'jd' },
  { to: '/gap', title: '差距图谱', desc: '看清先补什么技能、卡住什么角色', icon: '差距', key: 'gap' },
  { to: '/interview', title: '模拟面试', desc: '按岗位练习作答，结束后生成复盘', icon: '面试', key: 'interview' },
  { to: '/salary', title: '薪资测算', desc: '估算合理区间，准备谈薪话术', icon: '薪酬', key: 'salary' },
  { to: '/application', title: '投递跟踪', desc: '记录投递进展，复盘投递策略', icon: '投递', key: 'application' },
] as const

function cleanPreview(raw?: string | null) {
  if (!raw) return ''
  return raw
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/#{1,6}\s*/g, '')
    .replace(/\*\*|__/g, '')
    .replace(/`+/g, '')
    .replace(/\s+/g, ' ')
    .trim()
}

function sessionModule(s: SessionItem): string | null {
  const text = cleanPreview(s.preview)
  if (!text) return null
  if (/诊断完成|问题清单|缺少经历|缺少量化|简历/.test(text)) return '简历分析'
  if (/差距图谱|补齐|缺口/.test(text)) return '差距图谱'
  if (/匹配分|岗位匹配|JD/.test(text)) return '岗位匹配'
  if (/面试|出题|追问/.test(text)) return '模拟面试'
  if (/薪资|谈薪|要价/.test(text)) return '薪资测算'
  if (/投递|复盘/.test(text)) return '投递跟踪'
  return null
}

function sessionTitle(s: SessionItem) {
  const mod = sessionModule(s)
  if (mod) return `完成了${mod}`
  const text = cleanPreview(s.preview)
  if (!text) return `继续会话 ${s.thread_id.slice(-6)}`
  return text.slice(0, 28) + (text.length > 28 ? '…' : '')
}

function sessionHref(s: SessionItem): string {
  const text = cleanPreview(s.preview)
  const q = `?thread=${encodeURIComponent(s.thread_id)}`
  if (/诊断|简历|问题清单|缺少/.test(text)) return `/resume${q}`
  if (/差距|补齐|缺口/.test(text)) return `/gap${q}`
  if (/匹配|JD|岗位/.test(text)) return `/jd${q}`
  if (/面试|出题|追问/.test(text)) return `/interview${q}`
  if (/薪资|谈薪|要价/.test(text)) return `/salary${q}`
  if (/投递|复盘/.test(text)) return `/application${q}`
  return `/resume`
}

/** 平常三条：按用户进度挑「上传简历 / 岗位匹配 / 第 N 次面试复盘 / 第 N 次登记投递」 */
function buildTodos(opts: {
  hasResume: boolean
  hasJd: boolean
  finishedInterviews: number
  appCount: number
  pending?: unknown
}): { text: string; to: string }[] {
  const out: { text: string; to: string }[] = []
  const pending = opts.pending
  if (Array.isArray(pending)) {
    for (const item of pending) {
      const text = String(item || '').trim()
      if (!text) continue
      out.push({ text, to: '/profile' })
      if (out.length >= 3) return out
    }
  }

  const nextInterview = Math.max(1, opts.finishedInterviews + 1)
  const nextApp = Math.max(1, opts.appCount + 1)

  if (!opts.hasResume) out.push({ text: '上传一次简历', to: '/resume' })
  if (!opts.hasJd) out.push({ text: '进行岗位匹配', to: '/jd' })
  if (out.length < 3) {
    out.push({ text: `完成第${nextInterview}次面试复盘`, to: '/interview' })
  }
  if (out.length < 3) {
    out.push({ text: `完成第${nextApp}次登记投递`, to: '/application' })
  }
  if (out.length < 3 && opts.hasResume && opts.hasJd) {
    out.push({ text: '查看差距图谱', to: '/gap' })
  }
  return out.slice(0, 3)
}

export function WorkbenchPage() {
  const profile = useQuery({
    queryKey: ['profile'],
    queryFn: () => api<Profile>('/api/profile'),
  })
  const workspace = useWorkspace()
  const interviews = useQuery({
    queryKey: ['interviews'],
    queryFn: () => api<InterviewListItem[]>('/api/interview'),
  })
  const apps = useQuery({
    queryKey: ['applications'],
    queryFn: () => api<AppList>('/api/application/list'),
  })
  const sessions = useQuery({
    queryKey: ['chat-sessions'],
    queryFn: () => api<SessionItem[]>('/api/chat/sessions'),
  })

  const hasResume = !!workspace.data?.gates.has_resume
  const hasJd = !!workspace.data?.gates.has_match
  const interviewList = interviews.data || []
  const hasInterview = interviewList.length > 0
  const finishedInterviews = interviewList.filter((i) => i.status === 'finished').length
  const appCount = apps.data?.stats?.total || 0
  const hasApp = appCount > 0
  const inProgressInterview = interviewList.some((i) => i.status === 'in_progress')
  const factLines = profileFactLines(profile.data)
  const recentSessions = (sessions.data || []).slice(0, 4)

  const statusOf = (key: string): { label: string; cls: string } => {
    if (key === 'resume') return hasResume ? { label: '已完成', cls: 'done' } : { label: '可开始', cls: 'ready' }
    if (key === 'jd') {
      if (!hasResume) return { label: '待简历', cls: 'soon' }
      return hasJd ? { label: '已完成', cls: 'done' } : { label: '可开始', cls: 'ready' }
    }
    if (key === 'gap') {
      if (!hasResume || !hasJd) return { label: '待匹配', cls: 'soon' }
      return { label: '可开始', cls: 'ready' }
    }
    if (key === 'interview') {
      if (!hasResume || !hasJd) return { label: '待准备', cls: 'soon' }
      if (inProgressInterview) return { label: '进行中', cls: 'progress' }
      return hasInterview ? { label: '已练习', cls: 'done' } : { label: '可开始', cls: 'ready' }
    }
    if (key === 'salary') return { label: '可开始', cls: 'ready' }
    if (key === 'application') return hasApp ? { label: '跟踪中', cls: 'progress' } : { label: '可开始', cls: 'ready' }
    return { label: '可开始', cls: 'ready' }
  }

  const todos = buildTodos({
    hasResume,
    hasJd,
    finishedInterviews,
    appCount,
    pending: profile.data?.payload?.pending,
  })

  return (
    <div className="page workbench-page" data-wb="v2">
      <div className="wb-layout">
        <section className="wb-main">
          <div className="page-head">
            <div>
              <h1>求职工作台</h1>
            </div>
          </div>
          <div className="card-grid card-grid-2x3">
            {moduleDefs.map((m) => {
              const st = statusOf(m.key)
              return (
                <Link key={m.title} className={`module-card status-${st.cls}`} to={m.to}>
                  <div className="mod-icon">{m.icon}</div>
                  <div className="mod-body">
                    <h3>{m.title}</h3>
                    <p>{m.desc}</p>
                    <span className={`tag ${st.cls}`}>{st.label}</span>
                  </div>
                </Link>
              )
            })}
          </div>
        </section>

        <aside className="wb-side" aria-label="工作台侧栏">
          <section className="wb-side-block wb-side-block--profile">
            <h3>你的画像</h3>
            <ul className="profile-dot-list">
              {factLines.map((line) => (
                <li key={line.label}>
                  <span className="dot">·</span>
                  <span className="lab">{line.label}</span>
                  <span className="val" title={line.value}>
                    {line.value}
                  </span>
                </li>
              ))}
            </ul>
          </section>
          <div className="wb-side-sep" aria-hidden="true" />
          <section className="wb-side-block wb-side-block--todo">
            <h3>待办</h3>
            {todos.length === 0 ? (
              <p className="wb-side-empty">暂无待办。</p>
            ) : (
              <ul className="todo-list">
                {todos.map((t) => (
                  <li key={t.text} title={t.text}>
                    <Link to={t.to}>{t.text}</Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <div className="wb-side-sep" aria-hidden="true" />
          <section className="wb-side-block wb-side-block--recent">
            <h3>最近进展</h3>
            {recentSessions.length === 0 ? (
              <p className="wb-side-empty">暂无会话。</p>
            ) : (
              <ul className="todo-list">
                {recentSessions.map((s) => {
                  const title = sessionTitle(s)
                  return (
                    <li key={s.thread_id} title={title}>
                      <Link to={sessionHref(s)}>{title}</Link>
                    </li>
                  )
                })}
              </ul>
            )}
          </section>
        </aside>
      </div>
    </div>
  )
}
