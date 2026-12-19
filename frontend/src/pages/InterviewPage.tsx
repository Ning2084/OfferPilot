import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { ModuleConsole } from '../components/ModuleConsole'
import { displayJobTitle } from '../lib/jobTitle'
import { resumeDisplayName } from '../lib/resumeLabel'
import {
  createSpeechRecognition,
  speechRecognitionSupported,
  type BrowserSpeechRecognition,
} from '../lib/speechRecognition'
import {
  isSpeaking,
  speakText,
  stopSpeaking,
  ttsSupported,
  warmUpTtsVoices,
} from '../lib/speechTts'
import { getActiveResumeId, getSelectedJdId, setSelectedJdId } from '../lib/sessionContext'
import { useWorkspace } from '../lib/useWorkspace'
import type { InterviewSession } from '../types/interview'
import type { ResumeListItem } from '../types'

type JdListItem = {
  jd_id: string
  title?: string | null
  match_score?: number | null
}

type ChatMsg = {
  id: string
  role: 'user' | 'agent' | 'system'
  text: string
  /** 面试官题：默认提供朗读 */
  tts?: boolean
  /** 用户语音作答：可回放录音 */
  audioUrl?: string
}

const STEPS = [
  { id: 'dialog', label: '对话' },
  { id: 'review', label: '复盘' },
]

function MicIcon({ listening }: { listening: boolean }) {
  if (listening) {
    return (
      <svg className="ai-mic-icon" viewBox="0 0 24 24" aria-hidden width="20" height="20">
        <rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor" />
      </svg>
    )
  }
  return (
    <svg className="ai-mic-icon" viewBox="0 0 24 24" aria-hidden width="20" height="20">
      <path
        fill="currentColor"
        d="M12 14a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v5a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2z"
      />
    </svg>
  )
}

function SpeakerIcon() {
  return (
    <svg className="ai-mic-icon" viewBox="0 0 24 24" aria-hidden width="16" height="16">
      <path
        fill="currentColor"
        d="M3 10v4h4l5 4V6L7 10H3zm13.5 2a3.5 3.5 0 0 0-1.76-3.04v6.08A3.5 3.5 0 0 0 16.5 12zM14 4.16v2.06c2.89.86 5 3.54 5 6.78s-2.11 5.92-5 6.78v2.06c4.01-.91 7-4.49 7-8.84s-2.99-7.93-7-8.84z"
      />
    </svg>
  )
}

function buildMessages(
  session: InterviewSession,
  voiceAudio: Record<string, string>,
): ChatMsg[] {
  const out: ChatMsg[] = []
  const rounds = session.rounds || []
  const finished = session.status === 'finished'

  rounds.forEach((r) => {
    if (r.q) out.push({ id: `q-${r.index}`, role: 'agent', text: r.q, tts: true })
    if (r.a) {
      out.push({
        id: `a-${r.index}`,
        role: 'user',
        text: r.a,
        audioUrl: voiceAudio[`a-${r.index}`] || voiceAudio[`pending-${r.index}`],
      })
    }
    if (r.scores && r.a) {
      const s = r.scores
      out.push({
        id: `s-${r.index}`,
        role: 'system',
        text: `反馈：准确 ${s.accuracy} · 结构 ${s.structure} · 深度 ${s.depth} · 表达 ${s.expression}${
          r.advice ? `。${r.advice}` : ''
        }`,
      })
    }
  })

  if (finished && session.summary) {
    const sum = session.summary
    const dim = Object.entries(sum.by_dimension || {})
      .map(([k, v]) => `${k}=${v}`)
      .join(' · ')
    const lines = [
      `本轮结束 · 综合 ${sum.overall ?? '—'}`,
      dim ? `维度：${dim}` : '',
      sum.weak_tracks?.length ? `弱项：${sum.weak_tracks.join('、')}` : '',
      ...(sum.highlights || []),
      ...(sum.actions || []).map((a) => `建议：${a}`),
    ].filter(Boolean)
    out.push({ id: 'summary', role: 'agent', text: lines.join('\n'), tts: true })
  }

  return out
}

export function InterviewPage() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [params] = useSearchParams()
  const interviewId = params.get('id') || ''
  const [session, setSession] = useState<InterviewSession | null>(null)
  const [answer, setAnswer] = useState('')
  const [loadError, setLoadError] = useState<string | null>(null)
  const [degradedReason, setDegradedReason] = useState<string | null>(null)
  const [resumeId, setResumeId] = useState('')
  const [jdId, setJdId] = useState('')
  const bubblesRef = useRef<HTMLDivElement>(null)

  const workspace = useWorkspace()
  const resumes = useQuery({
    queryKey: ['resumes'],
    queryFn: () => api<ResumeListItem[]>('/api/resume'),
  })
  const jds = useQuery({
    queryKey: ['jds'],
    queryFn: () => api<JdListItem[]>('/api/jd'),
  })

  const detailQ = useQuery({
    queryKey: ['interview', interviewId],
    queryFn: () => api<InterviewSession>(`/api/interview/${interviewId}`),
    enabled: !!interviewId,
  })

  const resumeReady = !!workspace.data?.gates.has_resume
  const matchReady = !!workspace.data?.gates.has_match
  const activeResumeId =
    resumeId || workspace.data?.resume?.resume_id || getActiveResumeId() || ''
  const activeJdId = jdId || getSelectedJdId() || workspace.data?.jobs?.[0]?.jd_id || ''
  const jobOptions = workspace.data?.jobs?.length
    ? workspace.data.jobs.map((j) => ({
        jd_id: j.jd_id,
        title: j.title,
        match_score: j.match_score,
      }))
    : jds.data || []

  useEffect(() => {
    if (!interviewId) {
      setSession(null)
      setLoadError(null)
    }
  }, [interviewId])

  useEffect(() => {
    if (detailQ.data) {
      setSession(detailQ.data)
      setLoadError(null)
      if (detailQ.data.degraded) setDegradedReason('规则评分或规则题库')
    }
  }, [detailQ.data])

  useEffect(() => {
    if (detailQ.error) setLoadError((detailQ.error as Error).message)
  }, [detailQ.error])

  useEffect(() => {
    const el = bubblesRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [session, answer])

  const startMut = useMutation({
    mutationFn: () =>
      api<InterviewSession>('/api/interview/start', {
        method: 'POST',
        body: JSON.stringify({
          resume_id: activeResumeId || null,
          jd_id: activeJdId || null,
          difficulty: 'hard',
        }),
      }),
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: ['interviews'] })
      navigate(`/interview?id=${encodeURIComponent(data.interview_id)}`, { replace: true })
      setSession(data)
      if (data.degraded) setDegradedReason('规则评分或规则题库')
    },
  })

  const [pendingText, setPendingText] = useState<string | null>(null)
  const [pendingAudioUrl, setPendingAudioUrl] = useState<string | null>(null)
  const [voiceAudio, setVoiceAudio] = useState<Record<string, string>>({})
  const [listening, setListening] = useState(false)
  const [voiceHint, setVoiceHint] = useState<string | null>(null)
  const [voiceSupported] = useState(() => speechRecognitionSupported())
  const [canTts] = useState(() => ttsSupported())
  const [activeVoiceId, setActiveVoiceId] = useState<string | null>(null)
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null)
  const audioPlayerRef = useRef<HTMLAudioElement | null>(null)
  const activeVoiceIdRef = useRef<string | null>(null)
  const transcriptRef = useRef('')
  const listeningRef = useRef(false)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const mediaStreamRef = useRef<MediaStream | null>(null)
  const mediaChunksRef = useRef<Blob[]>([])
  const recordedUrlRef = useRef<string | null>(null)
  const pendingAudioRef = useRef<string | null>(null)

  const answerMut = useMutation({
    mutationFn: (text: string) =>
      api<InterviewSession>(`/api/interview/${session!.interview_id}/answer`, {
        method: 'POST',
        body: JSON.stringify({ answer: text }),
      }),
    onSuccess: (data, submittedText) => {
      const answeredRound =
        (data.rounds || []).find((r) => r.a === submittedText) ||
        (data.rounds || []).filter((r) => r.a).slice(-1)[0]
      const audioUrl = pendingAudioRef.current
      if (audioUrl && answeredRound) {
        const key = `a-${answeredRound.index}`
        setVoiceAudio((prev) => ({ ...prev, [key]: audioUrl }))
      }
      pendingAudioRef.current = null
      setPendingText(null)
      setPendingAudioUrl(null)
      setSession(data)
      setAnswer('')
      if (data.degraded) setDegradedReason('规则评分')
      qc.invalidateQueries({ queryKey: ['interviews'] })
      qc.invalidateQueries({ queryKey: ['interview', data.interview_id] })
      if (data.status === 'finished' || data.phase === 'finished_questions') {
        qc.invalidateQueries({ queryKey: ['profile'] })
      }
    },
    onError: (_err, text) => {
      setAnswer(text)
      pendingAudioRef.current = null
      setPendingText(null)
      setPendingAudioUrl(null)
      if (interviewId) {
        void api<InterviewSession>(`/api/interview/${interviewId}`).then(setSession)
      }
    },
  })

  const finishMut = useMutation({
    mutationFn: () =>
      api<InterviewSession>(`/api/interview/${session!.interview_id}/finish`, {
        method: 'POST',
        body: JSON.stringify({}),
      }),
    onSuccess: (data) => {
      setSession(data)
      qc.invalidateQueries({ queryKey: ['interviews'] })
      qc.invalidateQueries({ queryKey: ['interview', data.interview_id] })
      qc.invalidateQueries({ queryKey: ['profile'] })
    },
  })

  const finished = session?.status === 'finished' || session?.phase === 'finished_questions'
  const currentRound = session?.rounds?.[session.current_index ?? 0]
  const currentPrompt =
    session && !finished
      ? session.question || currentRound?.q || null
      : null
  const awaitingAnswer = !!currentRound && !currentRound.a && !pendingText
  const canAnswer = !!session && !finished && !!currentPrompt && awaitingAnswer && !answerMut.isPending
  const activeStep = finished ? 'review' : 'dialog'

  const messages = useMemo(() => {
    const base = session ? buildMessages(session, voiceAudio) : []
    if (pendingText) {
      const already = base.some((m) => m.role === 'user' && m.text === pendingText)
      if (!already) {
        base.push({
          id: 'pending-user',
          role: 'user',
          text: pendingText,
          audioUrl: pendingAudioUrl || undefined,
        })
      }
      if (answerMut.isPending && !finished) {
        base.push({
          id: 'pending-think',
          role: 'system',
          text: '面试官正在根据你的回答思考下一题…',
        })
      }
    }
    return base
  }, [session, pendingText, pendingAudioUrl, voiceAudio, answerMut.isPending, finished])

  function releaseMediaStream() {
    mediaStreamRef.current?.getTracks().forEach((t) => t.stop())
    mediaStreamRef.current = null
    mediaRecorderRef.current = null
  }

  function finalizeVoiceRecording(): Promise<string | null> {
    return new Promise((resolve) => {
      const mr = mediaRecorderRef.current
      if (!mr || mr.state === 'inactive') {
        resolve(recordedUrlRef.current)
        releaseMediaStream()
        return
      }
      mr.onstop = () => {
        let url = recordedUrlRef.current
        if (mediaChunksRef.current.length) {
          const blob = new Blob(mediaChunksRef.current, { type: 'audio/webm' })
          url = URL.createObjectURL(blob)
          recordedUrlRef.current = url
        }
        releaseMediaStream()
        resolve(url)
      }
      try {
        mr.stop()
      } catch {
        releaseMediaStream()
        resolve(recordedUrlRef.current)
      }
    })
  }

  function stopListening(opts?: { submit?: boolean }) {
    const rec = recognitionRef.current
    listeningRef.current = false
    setListening(false)
    setVoiceHint(null)
    try {
      rec?.stop()
    } catch {
      /* ignore */
    }
    recognitionRef.current = null

    void (async () => {
      const audioUrl = await finalizeVoiceRecording()
      if (!opts?.submit) return
      const text = transcriptRef.current.trim()
      if (text) submitAnswer(text, { audioUrl, fromVoice: true })
      else setVoiceHint('未识别到有效语音，请重试或改用文字')
    })()
  }

  async function startListening() {
    if (!voiceSupported || !canAnswer || answerMut.isPending || listening) return
    const rec = createSpeechRecognition()
    if (!rec) {
      setVoiceHint('当前浏览器不支持语音识别，请用 Chrome/Edge 或改用文字输入')
      return
    }
    stopSpeaking()
    recognitionRef.current = rec
    transcriptRef.current = ''
    recordedUrlRef.current = null
    mediaChunksRef.current = []
    listeningRef.current = true
    setListening(true)
    setVoiceHint(null)

    // 录音用于结束后回放；识别文本不实时写入输入框
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      mediaStreamRef.current = stream
      const mr = new MediaRecorder(stream)
      mediaRecorderRef.current = mr
      mr.ondataavailable = (e) => {
        if (e.data.size > 0) mediaChunksRef.current.push(e.data)
      }
      mr.start()
    } catch {
      // 无录音仍可 STT
    }

    rec.onresult = (ev) => {
      let finalChunk = ''
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        const piece = ev.results[i][0]?.transcript || ''
        if (ev.results[i].isFinal) finalChunk += piece
      }
      if (finalChunk) {
        transcriptRef.current = `${transcriptRef.current}${finalChunk}`.trim()
      }
      // 录音中不把转写同步到输入框
    }
    rec.onerror = (ev) => {
      const code = ev.error || 'error'
      if (code === 'aborted' || code === 'no-speech') return
      setVoiceHint(
        code === 'not-allowed'
          ? '请允许麦克风权限后再试'
          : `语音识别异常（${code}），可改用文字`,
      )
      listeningRef.current = false
      setListening(false)
      releaseMediaStream()
    }
    rec.onend = () => {
      if (listeningRef.current && recognitionRef.current === rec) {
        try {
          rec.start()
        } catch {
          listeningRef.current = false
          setListening(false)
        }
      }
    }
    try {
      rec.start()
    } catch {
      setVoiceHint('无法启动语音识别')
      setListening(false)
      listeningRef.current = false
      releaseMediaStream()
    }
  }

  function toggleVoice() {
    if (listening) {
      stopListening({ submit: true })
      return
    }
    void startListening()
  }

  function submitAnswer(
    raw: string,
    opts?: { audioUrl?: string | null; fromVoice?: boolean },
  ) {
    const text = raw.trim()
    if (!text || answerMut.isPending || !session) return
    if (listening) stopListening({ submit: false })
    const audioUrl = opts?.audioUrl || null
    pendingAudioRef.current = audioUrl
    setPendingText(text)
    setPendingAudioUrl(audioUrl)
    setAnswer('')
    setSession((prev) => {
      if (!prev) return prev
      const idx = prev.current_index ?? 0
      const rounds = (prev.rounds || []).map((r, i) =>
        i === idx && !r.a ? { ...r, a: text } : r,
      )
      return { ...prev, rounds }
    })
    answerMut.mutate(text)
  }

  function onSend() {
    if (!canAnswer || listening) return
    submitAnswer(answer)
  }

  function stopAudioPlayback() {
    const a = audioPlayerRef.current
    if (a) {
      a.pause()
      a.currentTime = 0
      audioPlayerRef.current = null
    }
  }

  function setVoiceActive(id: string | null) {
    activeVoiceIdRef.current = id
    setActiveVoiceId(id)
  }

  function toggleTts(id: string, text: string) {
    stopAudioPlayback()
    if (activeVoiceIdRef.current === id && isSpeaking()) {
      stopSpeaking()
      setVoiceActive(null)
      return
    }
    stopSpeaking()
    setVoiceActive(id)
    speakText(text, {
      onEnd: () => {
        if (activeVoiceIdRef.current === id) setVoiceActive(null)
      },
    })
  }

  function toggleAudio(id: string, url: string) {
    stopSpeaking()
    const cur = audioPlayerRef.current
    if (activeVoiceIdRef.current === id && cur && !cur.paused) {
      stopAudioPlayback()
      setVoiceActive(null)
      return
    }
    stopAudioPlayback()
    const a = new Audio(url)
    audioPlayerRef.current = a
    setVoiceActive(id)
    a.onended = () => {
      if (activeVoiceIdRef.current === id) setVoiceActive(null)
      audioPlayerRef.current = null
    }
    a.onerror = () => {
      if (activeVoiceIdRef.current === id) setVoiceActive(null)
      audioPlayerRef.current = null
    }
    void a.play().catch(() => {
      setVoiceActive(null)
      audioPlayerRef.current = null
    })
  }

  useEffect(() => {
    warmUpTtsVoices()
    return () => {
      listeningRef.current = false
      stopSpeaking()
      stopAudioPlayback()
      try {
        recognitionRef.current?.abort()
      } catch {
        /* ignore */
      }
      try {
        if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
          mediaRecorderRef.current.stop()
        }
      } catch {
        /* ignore */
      }
      releaseMediaStream()
    }
  }, [])

  return (
    <ModuleConsole
      className="module-page ai-interview-page"
      title="模拟面试"
      subtitle="个性化追问 · 面试官主导议程（共 5 轮）"
      steps={STEPS}
      activeStepId={activeStep}
      doneStepIds={finished ? ['dialog', 'review'] : session ? ['dialog'] : []}
      degradedReason={degradedReason}
      hideChat
      hideRail
    >
      {!session && (
        <section className="panel">
          <h2>开始对话</h2>
          {(!resumeReady || !matchReady) && (
            <div className="warn" style={{ marginTop: 8 }}>
              {!resumeReady && (
                <>
                  请先完成 <Link to="/resume">简历分析</Link>。
                </>
              )}
              {resumeReady && !matchReady && (
                <>
                  请先完成 <Link to="/jd">岗位匹配</Link>。
                </>
              )}
            </div>
          )}
          <div className="gap-controls" style={{ marginTop: 12 }}>
            <label>
              简历
              <select value={activeResumeId} onChange={(e) => setResumeId(e.target.value)}>
                {(resumes.data || []).map((r) => (
                  <option key={r.resume_id} value={r.resume_id}>
                    {resumeDisplayName(r)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              岗位
              <select
                value={activeJdId}
                onChange={(e) => {
                  setJdId(e.target.value)
                  setSelectedJdId(e.target.value || null)
                }}
              >
                {jobOptions.map((j) => (
                  <option key={j.jd_id} value={j.jd_id}>
                    {displayJobTitle(j.title)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="match-result-actions" style={{ marginTop: 14, justifyContent: 'flex-end' }}>
            <button
              type="button"
              className="resume-nav-btn solid"
              disabled={startMut.isPending || !resumeReady || !matchReady || !activeJdId}
              onClick={() => startMut.mutate()}
            >
              {startMut.isPending ? '准备中…' : '开始面试'}
            </button>
          </div>
          {startMut.isError && <p className="error">{(startMut.error as Error).message}</p>}
          {interviewId && detailQ.isLoading && <p className="muted">加载中…</p>}
          {loadError && <p className="error">{loadError}</p>}
        </section>
      )}

      {session && (
        <section className="panel ai-interview-panel">
          <div className="row-between ai-interview-toolbar">
            <span className="muted">
              {finished ? '本轮已结束' : answerMut.isPending ? '面试官思考中…' : '进行中'}
            </span>
            <div className="match-result-actions">
              {!finished && (
                <button
                  type="button"
                  className="resume-nav-btn ghost"
                  disabled={finishMut.isPending}
                  onClick={() => finishMut.mutate()}
                >
                  {finishMut.isPending ? '生成中…' : '提前结束'}
                </button>
              )}
              <button
                type="button"
                className="resume-nav-btn ghost"
                onClick={() => {
                  setSession(null)
                  navigate('/interview', { replace: true })
                }}
              >
                新开一场
              </button>
            </div>
          </div>

          <div className="resume-chat-panel ai-interview-chat">
            <div ref={bubblesRef} className="chat-bubbles resume-session-bubbles wx-chat">
              {messages.length === 0 ? (
                <p className="muted wx-chat-empty">面试官准备提问…</p>
              ) : (
                messages.map((m) => {
                  const voiceBtn =
                    m.tts && canTts ? (
                      <button
                        type="button"
                        className={`ai-bubble-voice-btn${activeVoiceId === m.id ? ' is-playing' : ''}`}
                        title={activeVoiceId === m.id ? '停止朗读' : '朗读'}
                        aria-label={activeVoiceId === m.id ? '停止朗读' : '朗读题目'}
                        onClick={() => toggleTts(m.id, m.text)}
                      >
                        <SpeakerIcon />
                      </button>
                    ) : m.audioUrl ? (
                      <button
                        type="button"
                        className={`ai-bubble-voice-btn is-user-audio${activeVoiceId === m.id ? ' is-playing' : ''}`}
                        title={activeVoiceId === m.id ? '停止播放' : '播放语音'}
                        aria-label={activeVoiceId === m.id ? '停止播放' : '播放语音回答'}
                        onClick={() => toggleAudio(m.id, m.audioUrl!)}
                      >
                        <SpeakerIcon />
                      </button>
                    ) : null
                  return (
                    <div key={m.id} className={`ai-msg-row ${m.role}`}>
                      <div className={`bubble wx-bubble ${m.role}`}>
                        <div className="bubble-text">{m.text}</div>
                      </div>
                      {voiceBtn}
                    </div>
                  )
                })
              )}
            </div>

            <div className={`ai-interview-composer${listening ? ' is-listening' : ''}`}>
              {listening && (
                <div className="ai-voice-banner" role="status">
                  <span className="ai-voice-pulse" aria-hidden />
                  正在语音作答（转写不实时显示）；再次点击麦克风结束并发送
                </div>
              )}
              {!listening && voiceHint && (
                <p className="muted ai-voice-hint">{voiceHint}</p>
              )}
              <div className="ai-interview-composer-row">
                <textarea
                  value={listening ? '' : answer}
                  onChange={(e) => setAnswer(e.target.value)}
                  rows={2}
                  disabled={!canAnswer || listening}
                  placeholder={
                    finished
                      ? '本轮已结束'
                      : listening
                        ? '语音录入中，结束后显示转写…'
                        : answerMut.isPending
                          ? '等待面试官出题…'
                          : canAnswer
                            ? '输入或语音回答…'
                            : '请稍候…'
                  }
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault()
                      onSend()
                    }
                  }}
                />
                <button
                  type="button"
                  className={`ai-composer-btn ai-interview-voice${listening ? ' is-on' : ''}`}
                  disabled={!canAnswer || !voiceSupported}
                  title={
                    !voiceSupported
                      ? '当前浏览器不支持语音'
                      : listening
                        ? '结束语音并发送'
                        : '语音作答'
                  }
                  aria-label={listening ? '结束语音并发送' : '语音作答'}
                  aria-pressed={listening}
                  onClick={toggleVoice}
                >
                  <MicIcon listening={listening} />
                </button>
                <button
                  type="button"
                  className="ai-composer-btn ai-interview-send"
                  disabled={!canAnswer || listening || !answer.trim()}
                  aria-label="发送"
                  onClick={onSend}
                >
                  发送
                </button>
              </div>
              {answerMut.isError && (
                <p className="error">{(answerMut.error as Error).message}</p>
              )}
            </div>
          </div>
        </section>
      )}
    </ModuleConsole>
  )
}
