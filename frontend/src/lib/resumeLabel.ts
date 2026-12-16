import type { ResumeListItem } from '../types'

/** 统一：解析姓名_上传文件名（不含问题数） */
export function resumeDisplayName(
  r: Pick<ResumeListItem, 'label' | 'name' | 'original_filename'> & { version?: number },
) {
  if (r.label?.trim()) return r.label.trim()
  const name = (r.name || '简历').trim() || '简历'
  const file = (r.original_filename || '').replace(/\.[^.]+$/, '').trim()
  if (file) return `${name}_${file}`
  return name
}
