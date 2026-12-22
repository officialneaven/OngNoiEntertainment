// Two backends behind one queue: VieNeu-TTS from the local server (natural 48 kHz voices)
// and the browser's own Web Speech API. The reader speaks through this single interface.
const synth = typeof window !== 'undefined' && 'speechSynthesis' in window ? window.speechSynthesis : null
const Audio = typeof window !== 'undefined' ? window.AudioContext || window.webkitAudioContext : null

export const supported = !!synth || !!Audio
const SAMPLE_RATE = 48000

const ABBR = /(?:^|[\s(])(?:TP|PGS|TS|ThS|BS|GS|Q|tr|Th|Nxb|NXB|St|Mr|Mrs|Dr)\.$/i
const LONG = 240

function cutLong(piece) {
  const parts = []
  let rest = piece
  while (rest.length > LONG) {
    let at = Math.max(rest.lastIndexOf(', ', LONG), rest.lastIndexOf('; ', LONG))
    if (at < LONG / 2) at = rest.lastIndexOf(' ', LONG)
    if (at < LONG / 2) at = LONG - 1
    parts.push(rest.slice(0, at + 1).trim())
    rest = rest.slice(at + 1).trim()
  }
  if (rest) parts.push(rest)
  return parts
}

const TERMINAL = /[.!?…:;]["'”’»)\]]*$/

// Join hard-wrapped lines back into one sentence. Headings and verse lines are short,
// so they stay separate; a long line without closing punctuation continues on the next.
function reflow(input) {
  const lines = []
  for (const raw of String(input || '').replace(/\r\n?/g, '\n').split('\n')) {
    const line = raw.replace(/\s+/g, ' ').trim()
    if (!line) continue
    const last = lines[lines.length - 1]
    if (last && last.length >= 35 && !TERMINAL.test(last)) lines[lines.length - 1] = last + ' ' + line
    else lines.push(line)
  }
  return lines
}

// Split prose into short sentences: Chrome cuts one utterance near 200-300 characters.
export function split(input) {
  const result = []
  for (const clean of reflow(input)) {
    const pieces = []
    let start = 0
    const keep = (piece) => {
      if (piece && /[\p{L}\p{N}]/u.test(piece)) pieces.push(piece)
    }
    for (const match of clean.matchAll(/[.!?…:]+["'”’»)\]]*(?=\s|$)/g)) {
      const end = match.index + match[0].length
      keep(clean.slice(start, end).trim())
      start = end
    }
    keep(clean.slice(start).trim())
    const merged = []
    for (let piece of pieces) {
      while (merged.length) {
        const last = merged[merged.length - 1]
        if (!(last.endsWith(':') || ABBR.test(last))) break
        merged.pop()
        piece = last + ' ' + piece
      }
      merged.push(piece)
    }
    result.push(...merged.flatMap(cutLong))
  }
  return result
}

// Only Vietnamese browser voices: the list stays short and English voices do not read Vietnamese text.
function browserVoices(any = false) {
  if (!synth) return []
  return [...synth.getVoices()]
    .filter((voice) => any || /^vi/i.test(voice.lang))
    .sort((a, b) => a.name.localeCompare(b.name))
}

export function onVoices(callback) {
  if (synth) {
    if (synth.addEventListener) synth.addEventListener('voiceschanged', callback)
    else synth.onvoiceschanged = callback
  }
  callback()
}

// --- catalog of voices: server voices first, then the browser's voices ---
const server = { voices: [], default: '' }
let discoverSeq = 0

export async function discover() {
  const seq = ++discoverSeq
  try {
    const response = await fetch('/api/tts/voices', { cache: 'no-store' })
    if (!response.ok) throw Error('tts')
    const data = await response.json()
    if (seq === discoverSeq) {
      server.voices = Array.isArray(data?.voices) ? data.voices.filter((voice) => voice && voice.id) : []
      server.default = data?.default || server.voices[0]?.id || ''
    }
  } catch {
    if (seq === discoverSeq) {
      server.voices = []
      server.default = ''
    }
  }
  return server.voices.length
}

export function catalog() {
  const list = server.voices.map((voice) => ({
    key: 'vieneu:' + voice.id,
    label: voice.name,
    kind: 'server',
    id: voice.id,
  }))
  // Giữ danh sách gọn: chỉ hiện giọng trình duyệt khi dịch vụ VieNeu chưa bật.
  let local = list.length ? [] : browserVoices()
  if (!list.length && !local.length) local = browserVoices(true)
  for (const voice of local)
    list.push({ key: 'browser:' + voice.name, label: `${voice.name} (${voice.lang})`, kind: 'browser', voice })
  return list
}

export function defaultKey() {
  if (server.voices.length) {
    const preferred = server.voices.find((voice) => voice.id === server.default) || server.voices[0]
    return 'vieneu:' + preferred.id
  }
  const voice = browserVoices()[0] || browserVoices(true)[0]
  return voice ? 'browser:' + voice.name : ''
}

// --- playback ---
let job = null
let cool = false
let context = null

export function audioContext() {
  if (!context) context = new Audio()
  return context
}

const modeOf = (option) => (option?.kind === 'server' && Audio ? 'server' : 'browser')

export function start(items, options = {}) {
  stop()
  if (!items.length) return false
  const option = options.voice || null
  const mode = modeOf(option)
  if (mode === 'browser' && !synth) return false
  const created = {
    items,
    index: 0,
    rate: options.rate || 1,
    option,
    mode,
    onSentence: options.onSentence,
    onProgress: options.onProgress,
    onDone: options.onDone,
    onError: options.onError,
    current: null,
    controller: null,
    sources: [],
    finish: null,
    timer: null,
    ticker: null,
  }
  job = created
  if (mode === 'server') {
    const ctx = audioContext()
    const doPlay = () => {
      if (ctx.state !== 'running') {
        failJob(created, 'Trình duyệt chặn âm thanh. Nhấn nút Nghe lại để cho phép phát.')
        return
      }
      playServer(created)
    }
    if (ctx.state === 'suspended') {
      ctx.resume().then(doPlay).catch(() => failJob(created, 'Không thể bật âm thanh. Kiểm tra cài đặt trình duyệt.'))
    } else {
      doPlay()
    }
  } else speakBrowser(created)
  return true
}

function clearProgress(created) {
  clearInterval(created.timer)
  created.timer = null
  clearInterval(created.ticker)
  created.ticker = null
}

function finishJob(created) {
  if (job !== created) return
  const done = created.onDone
  job = null
  clearProgress(created)
  done?.()
}

function failJob(created, message) {
  if (job !== created) return
  const fail = created.onError
  job = null
  clearProgress(created)
  fail?.(message)
}

function speakBrowser(created) {
  if (job !== created) return
  clearProgress(created)
  if (created.index >= created.items.length) return finishJob(created)
  const index = created.index
  const text = created.items[index]
  created.onSentence?.(index, text)
  const voice = created.option?.kind === 'browser' ? created.option.voice : null
  const utterance = new SpeechSynthesisUtterance(text)
  utterance.lang = voice?.lang || 'vi-VN'
  if (voice) utterance.voice = voice
  utterance.rate = created.rate
  // Word progress: a voice may report word boundaries; otherwise move a steady estimate.
  let ratio = 0
  let elapsed = 0
  const report = (value) => {
    ratio = Math.max(ratio, Math.min(1, value))
    created.onProgress?.(index, ratio)
  }
  utterance.onboundary = (event) => {
    if (job !== created || created.current !== utterance) return
    if (event.name && event.name !== 'word') return
    report((event.charIndex || 0) / Math.max(1, text.length))
  }
  created.timer = setInterval(() => {
    if (job !== created || created.current !== utterance) return
    if (!synth.paused) elapsed += 0.1
    report((elapsed * 14.5 * created.rate) / Math.max(1, text.length))
  }, 100)
  const advance = () => {
    if (job !== created || created.current !== utterance) return
    clearProgress(created)
    created.current = null
    created.index++
    speakBrowser(created)
  }
  utterance.onend = advance
  utterance.onerror = advance
  created.current = utterance
  if (synth.paused) synth.resume()
  if (cool) {
    cool = false
    setTimeout(() => {
      if (job === created) synth.speak(utterance)
    }, 60)
  } else synth.speak(utterance)
}

function stopServer(created) {
  clearProgress(created)
  // Invalidate every in-flight playServer loop for this job.
  created.run = (created.run || 0) + 1
  // Resolve any pending finish promise so playServer doesn't hang.
  if (created.finish) { try { created.finish() } catch {} created.finish = null }
  created.controller?.abort()
  created.controller = null
  for (const source of created.sources.splice(0)) {
    source.onended = null
    try {
      source.stop()
    } catch {
      /* nguồn đã kết thúc */
    }
  }
}

async function playServer(created) {
  if (job !== created) return
  if (created.index >= created.items.length) return finishJob(created)
  // Each stream gets its own run id so an aborted stream can never touch the next one.
  const run = (created.run = (created.run || 0) + 1)
  const live = () => job === created && created.run === run
  const index = created.index
  const text = created.items[index]
  const controller = new AbortController()
  created.controller = controller
  // Timeout until the next chunk arrives; long sentences stay alive while audio streams in.
  let timeoutId = null
  const armTimeout = () => {
    clearTimeout(timeoutId)
    timeoutId = setTimeout(() => controller.abort(), 30000)
  }
  const timeoutMessage = 'Giọng đọc VieNeu phản hồi quá chậm (timeout 30s). Kiểm tra dịch vụ TTS.'
  armTimeout()
  const ctx = audioContext()
  let response
  try {
    response = await fetch('/api/tts/speak', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, voice: created.option?.id || '' }),
      signal: controller.signal,
    })
    clearTimeout(timeoutId)
    if (!response.ok || !response.body) throw Error('tts')
  } catch (err) {
    clearTimeout(timeoutId)
    if (!live()) return
    if (controller.signal.aborted) return failJob(created, timeoutMessage)
    return failJob(created, 'Giọng đọc VieNeu chưa sẵn sàng. Hãy bật dịch vụ giọng đọc rồi thử lại.')
  }
  const reader = response.body.getReader()
  let rest = null
  let nextTime = 0
  let last = null
  let spoke = false
  let startAt = 0
  let endAt = 0
  let ratio = 0
  const report = () => {
    if (!spoke || !(endAt > startAt)) return
    // Scheduled on the AudioContext clock, so a pause stops the word progress too.
    ratio = Math.max(ratio, Math.min(1, (ctx.currentTime - startAt) / (endAt - startAt)))
    created.onProgress?.(index, ratio)
  }
  created.ticker = setInterval(report, 100)
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (!live()) return
      if (controller.signal.aborted) return failJob(created, timeoutMessage)
      if (done) break
      armTimeout()
      let bytes = value
      if (rest) {
        const merged = new Uint8Array(rest.length + bytes.length)
        merged.set(rest)
        merged.set(bytes, rest.length)
        bytes = merged
        rest = null
      }
      if (bytes.length % 2) {
        rest = bytes.slice(bytes.length - 1)
        bytes = bytes.subarray(0, bytes.length - 1)
      }
      if (!bytes.length) continue
      const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
      const count = bytes.byteLength / 2
      const buffer = ctx.createBuffer(1, count, SAMPLE_RATE)
      const channel = buffer.getChannelData(0)
      for (let i = 0; i < count; i++) channel[i] = view.getInt16(i * 2, true) / 32768
      const source = ctx.createBufferSource()
      source.buffer = buffer
      source.playbackRate.value = created.rate
      if ("preservesPitch" in source) source.preservesPitch = true
      source.connect(ctx.destination)
      const at = Math.max(ctx.currentTime + 0.04, nextTime)
      source.start(at)
      nextTime = at + buffer.duration / created.rate
      endAt = nextTime
      created.sources.push(source)
      last = source
      if (!spoke) {
        spoke = true
        startAt = at
        created.onSentence?.(index, text)
      }
      report()
    }
  } catch {
    clearTimeout(timeoutId)
    if (!live()) return
    if (controller.signal.aborted) return failJob(created, timeoutMessage)
    return failJob(created, 'Giọng đọc VieNeu bị ngắt giữa chừng.')
  }
  clearTimeout(timeoutId)
  if (!live()) return
  created.controller = null
  if (!last) {
    clearProgress(created)
    return failJob(created, 'Giọng đọc VieNeu không trả về âm thanh. Kiểm tra dịch vụ TTS.')
  }
  await new Promise((resolve) => {
    if (ctx.currentTime >= nextTime - 0.03) return resolve()
    created.finish = resolve
    last.onended = () => {
      created.finish = null
      resolve()
    }
  })
  if (!live()) return
  clearProgress(created)
  if (ratio < 1) created.onProgress?.(index, 1)
  created.index++
  playServer(created)
}

export function stop() {
  const old = job
  if (!old) return
  job = null
  clearProgress(old)
  old.finish?.()
  old.finish = null
  if (old.mode === 'server') stopServer(old)
  else {
    old.current = null
    if (synth && (synth.speaking || synth.pending || synth.paused)) {
      synth.cancel()
      cool = true
    }
  }
}

export function pause() {
  if (!job) return
  if (job.mode === 'server') {
    if (context?.state === 'running') context.suspend().catch(() => {})
  } else synth?.pause()
}

export function resume() {
  if (!job) return
  if (job.mode === 'server') {
    if (context?.state === 'suspended') context.resume().catch(() => {})
  } else synth?.resume()
}

export function paused() {
  if (!job) return false
  return job.mode === 'server' ? context?.state === 'suspended' : !!synth?.paused
}

function restartBrowser(created) {
  created.current = null
  cool = false
  synth.cancel()
  setTimeout(() => {
    if (job === created) speakBrowser(created)
  }, 60)
}

export function setRate(rate) {
  if (!job) return
  const created = job
  created.rate = rate
  if (created.mode === 'server') return
  restartBrowser(created)
}

export async function setVoice(option) {
  if (!job) return
  const created = job
  clearProgress(created)
  const mode = modeOf(option)
  created.option = option
  const wasServer = created.mode === 'server'
  if (wasServer) stopServer(created)
  else {
    created.current = null
    if (synth && (synth.speaking || synth.pending || synth.paused)) {
      synth.cancel()
      cool = true
    }
  }
  // Guard: ensure index is valid (not past end of list).
  if (created.index >= created.items.length) created.index = Math.max(0, created.items.length - 1)
  created.mode = mode
  if (mode === 'server') {
    const ctx = audioContext()
    try {
      if (ctx.state === 'suspended') await ctx.resume()
    } catch {}
    if (ctx.state !== 'running') {
      failJob(created, 'Trình duyệt chặn âm thanh. Nhấn nút Nghe lại để cho phép phát.')
      return
    }
    playServer(created).catch(() => {
      if (job === created) failJob(created, 'Không đổi được giọng. Hãy thử lại.')
    })
  } else if (wasServer) speakBrowser(created)
  else restartBrowser(created)
}
