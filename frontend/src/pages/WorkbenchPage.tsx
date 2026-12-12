import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import type { Profile, User } from '../types'

const modules = [
  { to: '/resume', title: '简历分析', desc: '上传、结构化预览与问题清单', ready: true },
  { to: '/jd', title: 'JD 匹配', desc: '解析岗位要求并给出可解释匹配分', ready: true },
  { to: '/gap', title: '差距图谱', desc: '技能因果链与 SVG 关系图', ready: true },
  { to: '/interview', title: '模拟面试', desc: '定制出题、追问与四维复盘', ready: true },
  { to: '#', title: '薪资测算', desc: '即将开放', ready: false },
  { to: '#', title: '投递跟踪', desc: '即将开放', ready: false },
]

export function WorkbenchPage() {
  const me = useQuery({
    queryKey: ['me'],
    queryFn: () => api<User>('/api/auth/me'),
  })
  const profile = useQuery({
    queryKey: ['profile'],
    queryFn: () => api<Profile>('/api/profile'),
  })

  return (
    <div className="page">
      <header className="topbar">
        <div>
          <strong>OfferPilot</strong>
          <span className="pill">{me.data?.username || '…'}</span>
        </div>
        <p className="muted">{profile.data?.summary || '加载画像…'}</p>
      </header>
      <h1>工作台</h1>
      <p className="muted">选择一个模块开始。当前可进入简历、JD、差距图谱与模拟面试。</p>
      <div className="card-grid">
        {modules.map((m) =>
          m.ready ? (
            <Link key={m.title} className="module-card" to={m.to}>
              <h3>{m.title}</h3>
              <p>{m.desc}</p>
              <span className="tag ready">可用</span>
            </Link>
          ) : (
            <div key={m.title} className="module-card disabled">
              <h3>{m.title}</h3>
              <p>{m.desc}</p>
              <span className="tag">即将开放</span>
            </div>
          ),
        )}
      </div>
    </div>
  )
}
