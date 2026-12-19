/** 展示用岗位名：去掉末尾技术栈括号，如「后端工程师(Python)」→「后端工程师」 */
export function displayJobTitle(title?: string | null, fallback = '未命名岗位'): string {
  let t = (title || '').trim()
  if (!t) return fallback
  // 反复去掉末尾 (...) / （...）
  for (let i = 0; i < 3; i++) {
    const next = t.replace(/\s*[（(][^）)]*[）)]\s*$/u, '').trim()
    if (next === t) break
    t = next
  }
  return t || fallback
}
