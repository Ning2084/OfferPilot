/** Browser speechSynthesis TTS — prefer soft zh-CN female voices. */

export type SpeakOptions = {
  lang?: string
  onEnd?: () => void
  onStart?: () => void
}

let voicesReady = false

function ensureVoices(): SpeechSynthesisVoice[] {
  if (typeof window === 'undefined' || !window.speechSynthesis) return []
  const list = window.speechSynthesis.getVoices()
  if (list.length) voicesReady = true
  return list
}

/** Warm up voice list (Chrome loads async). */
export function warmUpTtsVoices() {
  if (typeof window === 'undefined' || !window.speechSynthesis) return
  ensureVoices()
  window.speechSynthesis.onvoiceschanged = () => {
    voicesReady = true
  }
}

/**
 * Prefer natural Chinese female voices when available.
 * Fallbacks stay zh-CN; avoid overly metallic default English voices.
 */
export function pickSoftFemaleZhVoice(): SpeechSynthesisVoice | null {
  const voices = ensureVoices()
  if (!voices.length) return null

  const zh = voices.filter((v) => /zh|cmn|chinese/i.test(`${v.lang} ${v.name}`))
  const pool = zh.length ? zh : voices

  const preferredName = [
    /xiaoxiao/i,
    /xiaoyi/i,
    /xiaohan/i,
    /huihui/i,
    /yaoyao/i,
    /tingting/i,
    /meijia/i,
    /hanhan/i,
    /google.*普通话.*女|google.*mandarin.*female/i,
    /microsoft.*(xiaoxiao|xiaoyi|huihui|yaoyao)/i,
    /female/i,
    /女/i,
  ]

  for (const re of preferredName) {
    const hit = pool.find((v) => re.test(v.name))
    if (hit) return hit
  }

  // Prefer local zh-CN
  return (
    pool.find((v) => /zh-CN/i.test(v.lang) && v.localService) ||
    pool.find((v) => /zh-CN/i.test(v.lang)) ||
    pool[0] ||
    null
  )
}

export function isSpeaking(): boolean {
  return typeof window !== 'undefined' && !!window.speechSynthesis?.speaking
}

export function speakText(text: string, opts: SpeakOptions = {}) {
  const t = (text || '').trim()
  if (!t || typeof window === 'undefined' || !window.speechSynthesis) return false

  window.speechSynthesis.cancel()

  const speakNow = () => {
    const u = new SpeechSynthesisUtterance(t)
    u.lang = opts.lang || 'zh-CN'
    // 更柔和、少“播报感”
    u.rate = 0.92
    u.pitch = 1.08
    u.volume = 1
    const voice = pickSoftFemaleZhVoice()
    if (voice) {
      u.voice = voice
      if (voice.lang) u.lang = voice.lang
    }
    u.onstart = () => opts.onStart?.()
    u.onend = () => opts.onEnd?.()
    u.onerror = () => opts.onEnd?.()
    window.speechSynthesis.speak(u)
  }

  // Chrome: voices may be empty until voiceschanged
  if (!voicesReady && !ensureVoices().length) {
    const once = () => {
      window.speechSynthesis.removeEventListener('voiceschanged', once)
      speakNow()
    }
    window.speechSynthesis.addEventListener('voiceschanged', once)
    // also try shortly after
    window.setTimeout(speakNow, 120)
  } else {
    speakNow()
  }
  return true
}

export function stopSpeaking() {
  if (typeof window !== 'undefined' && window.speechSynthesis) {
    window.speechSynthesis.cancel()
  }
}

export function ttsSupported(): boolean {
  return typeof window !== 'undefined' && !!window.speechSynthesis
}
