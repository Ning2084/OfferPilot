import { displayJobTitle } from './jobTitle'
import type { Profile } from '../types'

/** Human job-seeking stages only — never module / skill codes */
const HUMAN_STAGES = new Set([
  '求职中',
  '面试中',
  '校招',
  '社招',
  '转行',
  '准备中',
  '已拿offer',
  '暂缓',
])

const SKILL_AS_STAGE = new Set([
  'mock_interview',
  'resume_diagnose',
  'jd_analyze',
  'gap_graph',
  'salary_plan',
  'application_review',
  'resume_rewrite',
  'session',
  '模拟面试',
  '简历诊断',
  '岗位匹配',
  '差距图谱',
  '薪资测算',
  '投递复盘',
  '简历改写',
])

const DATASET_OR_MODEL = new Set([
  'coco',
  'mscoco',
  'imagenet',
  'cifar',
  'cifar10',
  'mnist',
  'visdrone',
  'kitti',
  'nuscenes',
  'waymo',
  'cityscapes',
  'dota',
  'detr',
  'dino',
  'yolo',
  'yolov5',
  'yolov8',
  'resnet',
  'resnet50',
  'vit',
  'swin',
  'bert',
  'ssd',
  'unet',
  'maskrcnn',
  'fasterrcnn',
  'transformer',
])

const TECH_ALLOW = new Set([
  'python',
  'java',
  'golang',
  'go',
  'c++',
  'cpp',
  'javascript',
  'typescript',
  'pytorch',
  'tensorflow',
  'keras',
  'opencv',
  'numpy',
  'pandas',
  'fastapi',
  'flask',
  'django',
  'redis',
  'mysql',
  'postgresql',
  'mongodb',
  'docker',
  'kubernetes',
  'k8s',
  'linux',
  'git',
  'react',
  'vue',
  'cuda',
  'tensorrt',
  'langchain',
  'spark',
])

function normSkill(name: string): string {
  return name.trim().toLowerCase().replace(/[\s_·]/g, '')
}

function isTechSkill(name: string): boolean {
  const raw = name.trim()
  if (!raw || raw.length > 32) return false
  const key = normSkill(raw)
  if (!key) return false
  if (TECH_ALLOW.has(key)) return true
  if (DATASET_OR_MODEL.has(key)) return false
  if (/^(coco|voc|imagenet|cifar|visdrone|kitti|dota)[\w-]*$/i.test(key)) return false
  if (/^(yolo|detr|dino|resnet|vit|swin|bert|gpt)[\w-]*$/i.test(key)) return false
  if (/沟通|抗压|责任心|团队合作|学习能力/.test(raw)) return false
  return /[A-Za-z]/.test(raw) || /编程|开发|框架|数据库|中间件|容器|微服务/.test(raw)
}

export function normalizeStage(raw: string): string {
  const s = raw.trim()
  if (!s || SKILL_AS_STAGE.has(s) || SKILL_AS_STAGE.has(s.toLowerCase())) return ''
  if (HUMAN_STAGES.has(s)) return s
  if (/^[a-z][a-z0-9_]+$/i.test(s)) return ''
  return s.slice(0, 32)
}

function skillNames(payload: Record<string, unknown>, limit = 5): string[] {
  const skills = payload.skills
  let names: string[] = []
  if (Array.isArray(skills)) {
    names = skills.map((s) => String(s).trim()).filter(Boolean)
  } else if (skills && typeof skills === 'object') {
    names = Object.keys(skills as Record<string, unknown>)
      .map((k) => String(k).trim())
      .filter(Boolean)
  } else if (Array.isArray(payload.target_stack)) {
    names = (payload.target_stack as unknown[]).map((s) => String(s).trim()).filter(Boolean)
  }
  const out: string[] = []
  const seen = new Set<string>()
  for (const n of names) {
    if (!isTechSkill(n)) continue
    const k = normSkill(n)
    if (seen.has(k)) continue
    seen.add(k)
    out.push(n)
    if (out.length >= limit) break
  }
  return out
}

/** 一行一条的画像展示（档案页等） */
export function profileFactLines(profile?: Profile | null): { label: string; value: string }[] {
  const p = (profile?.payload || {}) as Record<string, unknown>
  const roles = Array.isArray(p.target_roles)
    ? (p.target_roles as string[]).map(String).filter(Boolean)
    : []
  const roleRaw =
    (typeof p.target_role === 'string' && p.target_role) || roles[0] || ''
  const locs = Array.isArray(p.location_pref)
    ? (p.location_pref as string[]).map(String).filter(Boolean)
    : []
  const city =
    (typeof p.salary_city === 'string' && p.salary_city) || locs[0] || ''
  const role = roleRaw ? displayJobTitle(roleRaw, roleRaw) : ''
  const target = [role || '未定', city].filter(Boolean).join('/')

  const skills = skillNames(p, 5)
  const years = p.years != null && p.years !== '' ? `${p.years}年` : ''
  const edu = p.education
  let degree = ''
  if (edu && typeof edu === 'object') {
    degree = String((edu as { degree?: string }).degree || '').trim()
  }
  const yearsLine = [years, degree].filter(Boolean).join('·') || '未填'

  const sal = p.salary_expect
  let expect = ''
  if (sal && typeof sal === 'object') {
    const s = sal as { min?: number; max?: number; unit?: string }
    const unit = String(s.unit || 'K').replace(/\*.*$/, '').replace(/k/i, 'K') || 'K'
    if (s.min != null && s.max != null && s.min !== s.max) expect = `${s.min}-${s.max}${unit}`
    else if (s.min != null || s.max != null) expect = `${s.min ?? s.max}${unit}`
  } else if (p.salary_ask != null && p.salary_ask !== '') {
    expect = `${p.salary_ask}K`
  }

  const cons = Array.isArray(p.constraints)
    ? (p.constraints as string[]).map(String).filter(Boolean)
    : []
  const note =
    (typeof p.preference_note === 'string' && p.preference_note) || cons[0] || ''

  const stage = normalizeStage(typeof p.stage === 'string' ? p.stage : '')

  const lines: { label: string; value: string }[] = [
    { label: '目标', value: target || '未设定' },
    { label: '技能', value: skills.length ? skills.join('、') : '未填' },
    { label: '年限', value: yearsLine },
    { label: '期望', value: expect || '未填' },
  ]
  if (note) lines.push({ label: '偏好', value: note.slice(0, 48) })
  if (stage) lines.push({ label: '阶段', value: stage })
  return lines
}
