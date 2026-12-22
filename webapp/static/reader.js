import { clearChapters, indexBook, locate, updateChapter, dismiss, chapterState } from './chapters.js'
import { $, el, button, icon, stored, store, api, retry, staticSite } from './ui.js'
import { beginStream, stopStream, fetchPage, offset, restore, updateStream } from './stream.js'
import * as tts from './tts.js'

const paper = $('#paper')
const saved = $('#saved')
export const marks = stored('progress', {})
window.addEventListener('sync-data', ({ detail }) => {
  if (detail.includes('progress')) Object.assign(marks, stored('progress', {}))
})
let current,
  pageData,
  ticket = 0,
  pending,
  previousFocus,
  onExit
let textSize = stored('readSize', 2),
  imageSize = stored('imageSize', 0)
let saving = Promise.resolve()
let speech = null
const key = () => 'book_' + current.id

export async function syncMarks() {
  if (staticSite) return
  try {
    const remote = await api('progress')
    for (const [id, mark] of Object.entries(remote)) {
      if (mark.updated >= (marks[id]?.updated || 0)) marks[id] = mark
    }
    store('progress', marks)
  } catch {
    /* Giữ dấu cục bộ khi mất kết nối. */
  }
}
function save() {
  clearTimeout(pending)
  if (!current || !pageData) return
  const note = $('#note')?.value.trim() || ''
  const fallback = pageData.type === 'fallback'
  if (fallback && !note) return
  const id = key()
  const record = {
    name: current.name,
    page: pageData.page || 0,
    offset: offset(),
    continuous: true,
    original: pageData.original,
    position: fallback ? note : 'Trang ' + (pageData.page + 1) + ' / ' + pageData.pages,
    note,
    speechChapter: speech?.chapter ?? null,
    speechSentence: speech?.sentence ?? 0,
    updated: Date.now() / 1000,
  }
  const old = marks[id]
  if (
    old?.position === record.position &&
    old.original === record.original &&
    Math.abs(old.offset - record.offset) < 0.001 &&
    (old.speechChapter ?? null) === record.speechChapter &&
    (old.speechSentence ?? 0) === record.speechSentence
  )
    return
  marks[id] = record
  const local = store('progress', marks)
  if (staticSite) {
    saved.textContent = local ? 'Đã lưu trên thiết bị này' : 'Chưa lưu được vị trí đọc.'
    return
  }
  const owner = ticket
  saved.textContent = 'Đang lưu…'
  saving = saving.then(async () => {
    try {
      const res = await api('progress', {
        method: 'POST',
        keepalive: true,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ key: id, ...record }),
      })
      if (marks[id] === record) {
        record.updated = res.value.updated
        store('progress', marks)
      }
      if (ticket === owner)
        saved.textContent = 'Đã lưu vị trí đọc'
    } catch {
      if (ticket === owner)
        saved.textContent = local ? 'Chỉ lưu trên thiết bị này' : 'Chưa lưu được. Hãy thử lại.'
    }
  })
}
// --- Nghe đọc (Web Speech API) ---
const listenBar = $('#pager')
const listenButton = $('#listen')
const selectionButton = $('#speak-selection')
const voiceKey = 'ttsVoice'
const rateKey = 'ttsRate'
let listenOwner = 0
let listening = false
let session = null
let spoken = null
let speechTimer
let followTicket = 0

const bookTitle = () => ($('#book-title').textContent || current?.name || '').trim()
function chapterNumber(row, index) {
  if (Number.isInteger(row?.number)) return row.number
  const match = String(row?.label || row?.title || '').match(/\d{1,4}/)
  return match ? Number(match[0]) : index + 1
}

function docSo(value) {
  const units = ['không', 'một', 'hai', 'ba', 'bốn', 'năm', 'sáu', 'bảy', 'tám', 'chín']
  if (!Number.isInteger(value) || value < 0 || value > 999) return String(value)
  if (value < 10) return units[value]
  if (value < 100) {
    const tens = Math.floor(value / 10)
    const rest = value % 10
    let text = tens === 1 ? 'mười' : units[tens] + ' mươi'
    if (rest === 1 && tens > 1) text += ' mốt'
    else if (rest === 5) text += ' lăm'
    else if (rest) text += ' ' + units[rest]
    return text
  }
  const head = units[Math.floor(value / 100)] + ' trăm'
  const rest = value % 100
  if (!rest) return head
  return head + (rest < 10 ? ' linh ' + units[rest] : ' ' + docSo(rest))
}

const greetNew = () => `Xin được giới thiệu đến quý vị thính giả tác phẩm mang tên "${bookTitle()}".`
const greetContinue = (row, index) =>
  `Xin được tiếp tục gửi đến quý vị tác phẩm "${bookTitle()}"` +
  (row ? `, chương số ${docSo(chapterNumber(row, index))}.` : '.')
const greetChapter = (row, index) =>
  `Chương số ${docSo(chapterNumber(row, index))}${row?.title ? ': ' + row.title : ''}.`
const greetEnd = () =>
  `Tác phẩm mang tên "${bookTitle()}" cũng đã đến hồi kết, xin chào và hẹn gặp lại quý vị thính giả.`

function normalizeText(raw) {
  const chars = []
  const map = []
  let space = false
  for (let i = 0; i < raw.length; i++) {
    if (/\s/.test(raw[i])) {
      if (space) continue
      space = true
      chars.push(' ')
    } else {
      space = false
      chars.push(raw[i])
    }
    map.push(i)
  }
  return { text: chars.join(''), map }
}

async function mapChapter(id, sentences, firstPage, lastPage) {
  const locations = new Array(sentences.length).fill(null)
  const where = []
  const pageEnd = new Map()
  let combined = ''
  for (let page = firstPage; page <= lastPage; page++) {
    let text = ''
    try {
      const data = await api('drive/file/' + id + '/read?page=' + page + '&original=false')
      if (data?.type === 'text') text = data.text || ''
    } catch {
      continue
    }
    if (!text) continue
    const { text: flat, map } = normalizeText(text)
    let start = 0
    let end = flat.length
    while (start < end && flat[start] === ' ') start++
    while (end > start && flat[end - 1] === ' ') end--
    if (start >= end) continue
    if (combined) {
      combined += ' '
      where.push(null)
    }
    for (let i = start; i < end; i++) where.push({ page, offset: map[i] })
    combined += flat.slice(start, end)
    pageEnd.set(page, text.length)
  }
  let cursor = 0
  let from = 0
  while (cursor < sentences.length) {
    const needle = sentences[cursor].replace(/\s+/g, ' ').trim()
    if (!needle) {
      cursor++
      continue
    }
    const at = combined.indexOf(needle, from)
    if (at < 0) {
      cursor++
      continue
    }
    const first = where[at]
    const last = where[at + needle.length - 1]
    if (first && last) {
      locations[cursor] = {
        page: first.page,
        from: first.offset,
        to: first.page === last.page ? last.offset + 1 : (pageEnd.get(first.page) ?? first.offset + 1),
      }
    }
    from = at + needle.length
    cursor++
  }
  return locations
}

async function loadSpeech(owner, target) {
  const id = current.id
  const rows = chapterState().items
  const query = target.chapter == null ? 'page=' + target.page : 'chapter=' + target.chapter
  const data = await api('drive/file/' + id + '/speech?' + query)
  if (owner !== listenOwner) return null
  const sentences = tts.split(data.text || '')
  const first = data.page ?? 0
  const next = target.chapter == null ? null : data.next
  const nextRow = next != null ? rows[next] : null
  const last = nextRow ? nextRow.page : Math.max(first, (data.pages || first + 1) - 1)
  const locations = await mapChapter(id, sentences, first, last)
  if (owner !== listenOwner) return null
  return { owner, chapter: target.chapter, page: data.page, next, sentences, locations }
}

async function safeSpeech(owner, target) {
  try {
    return await loadSpeech(owner, target)
  } catch (error) {
    if (owner === listenOwner) {
      const message = error?.message || 'Chưa tải được nội dung để đọc.'
      stopListening()
      saved.textContent = message
    }
    return null
  }
}

function clearHighlight() {
  for (const mark of paper.querySelectorAll('mark.tts-now, mark.tts-word')) {
    const parent = mark.parentNode
    mark.replaceWith(...mark.childNodes)
    parent?.normalize()
  }
}

function applyMarks(article, from, to, className = 'tts-now') {
  const walker = document.createTreeWalker(article, NodeFilter.SHOW_TEXT)
  const nodes = []
  for (let node = walker.nextNode(); node; node = walker.nextNode()) nodes.push(node)
  let base = 0
  for (const node of nodes) {
    const length = node.data.length
    const start = Math.max(from - base, 0)
    const end = Math.min(to - base, length)
    base += length
    if (end <= start) continue
    let target = node
    if (end < target.data.length) target.splitText(end)
    if (start > 0) target = target.splitText(start)
    const mark = document.createElement('mark')
    mark.className = className
    target.replaceWith(mark)
    mark.append(target)
  }
}

// Map each word of the split sentence back to its place in the page text.
function sentenceWords(article, from, to, sentence) {
  if (!sentence) return null
  const { text, map } = normalizeText(article.textContent.slice(from, to))
  const offset = text.indexOf(sentence)
  if (offset < 0) return null
  const words = []
  for (const match of sentence.matchAll(/\S+/g)) {
    const a = offset + match.index
    const b = a + match[0].length - 1
    words.push({ from: from + map[a], to: from + map[b] + 1, at: match.index / sentence.length })
  }
  return words.length ? words : null
}

function paintSentence(article) {
  clearHighlight()
  if (!spoken) return
  const { from, to, words } = spoken
  if (!words || !words.length) {
    applyMarks(article, from, to, 'tts-now')
    return
  }
  const index = Math.max(0, Math.min(spoken.word, words.length - 1))
  const word = words[index]
  if (word.from > from) applyMarks(article, from, word.from, 'tts-now')
  applyMarks(article, word.from, word.to, 'tts-word')
  if (word.to < to) applyMarks(article, word.to, to, 'tts-now')
}

function showSentence(article) {
  if (!spoken) return
  const kept = spoken.words ? spoken.word : 0
  spoken.article = article
  spoken.words = sentenceWords(article, spoken.from, spoken.to, spoken.sentence)
  spoken.word = spoken.words ? Math.min(kept, spoken.words.length - 1) : 0
  paintSentence(article)
  article.querySelector('mark.tts-now, mark.tts-word')?.scrollIntoView({ block: 'center', inline: 'nearest' })
}

function showWord(index, ratio) {
  if (!spoken || spoken.index !== index || !spoken.words || !spoken.article) return
  const value = Math.max(0, Math.min(0.9999, ratio))
  let found = 0
  for (let i = 0; i < spoken.words.length; i++) if (spoken.words[i].at <= value) found = i
  if (found === spoken.word) return
  spoken.word = found
  paintSentence(spoken.article)
}

function setListenBar(open) {
  listening = open
  for (const id of ['listen-toggle', 'listen-stop'])
    document.querySelectorAll('#' + id).forEach((el) => (el.hidden = !open))
  listenButton.classList.toggle('primary', open)
  listenButton.setAttribute('aria-pressed', String(open))
}

function setPaused(paused) {
  const toggle = $('#listen-toggle')
  toggle.replaceChildren(icon(paused ? 'play' : 'pause'))
  const label = paused ? 'Tiếp tục đọc' : 'Tạm dừng đọc'
  toggle.setAttribute('aria-label', label)
  toggle.title = label
}

function stopListening() {
  listenOwner++
  followTicket++
  session = null
  spoken = null
  tts.stop()
  clearTimeout(speechTimer)
  clearHighlight()
  if (listening) setListenBar(false)
  selectionButton.hidden = true
}

let voiceLoad = 0
async function loadVoices() {
  const load = ++voiceLoad
  const select = $('#listen-voice')
  const settingsSelect = $('#settings-voice')
  await tts.discover()
  if (load !== voiceLoad) return
  const previous = stored(voiceKey, '')
  const options = tts.catalog()
  if (!options.length) {
    for (const target of [select, settingsSelect]) {
      if (!target) continue
      const option = el('option', '', 'Chưa có giọng đọc')
      option.value = ''
      target.replaceChildren(option)
    }
    return
  }
  const group = (label, list) => {
    if (!list.length) return null
    const node = document.createElement('optgroup')
    node.label = label
    node.append(
      ...list.map((option) => {
        const item = el('option', '', option.label)
        item.value = option.key
        return item
      }),
    )
    return node
  }
  const groups = () =>
    [
      group('Giọng VieNeu (máy chủ)', options.filter((option) => option.kind === 'server')),
      group('Giọng trình duyệt (tiếng Việt)', options.filter((option) => option.kind === 'browser')),
    ].filter(Boolean)
  select.replaceChildren(...groups())
  const chosen =
    options.find((option) => option.key === previous) ||
    options.find((option) => option.key === tts.defaultKey()) ||
    options[0]
  select.value = chosen.key
  if (settingsSelect) {
    settingsSelect.replaceChildren(...groups())
    settingsSelect.value = chosen.key
  }
}

export const refreshVoices = () => loadVoices()

const currentVoice = () => tts.catalog().find((option) => option.key === $('#listen-voice').value) || null
const currentRate = () => Number($('#listen-rate').value) || 1

function speakError(message, owner) {
  if (owner !== listenOwner) return
  stopListening()
  saved.textContent = message
}

function speakLine(text, owner, then) {
  const started = tts.start([text], {
    rate: currentRate(),
    voice: currentVoice(),
    onDone: () => {
      if (owner === listenOwner) then?.()
    },
    onError: (message) => speakError(message, owner),
  })
  if (!started) speakError('Chưa có giọng đọc phù hợp. Hãy bật dịch vụ giọng đọc hoặc chọn giọng khác.', owner)
}

const saveSoon = () => {
  clearTimeout(speechTimer)
  speechTimer = setTimeout(save, 600)
}

function play(owner, loaded, index) {
  if (owner !== listenOwner || !loaded) return
  if (!loaded.sentences.length) {
    stopListening()
    saved.textContent = 'Phần này không có chữ để đọc.'
    return
  }
  const start = Math.max(0, Math.min(index || 0, loaded.sentences.length - 1))
  session = loaded
  if (loaded.chapter != null) {
    speech = { chapter: loaded.chapter, sentence: start }
    saveSoon()
  }
  const started = tts.start(loaded.sentences.slice(start), {
    rate: currentRate(),
    voice: currentVoice(),
    onSentence: (offset) => follow(owner, start + offset),
    onProgress: (offset, ratio) => {
      if (owner === listenOwner) showWord(start + offset, ratio)
    },
    onDone: () => advance(owner),
    onError: (message) => speakError(message, owner),
  })
  if (!started) speakError('Chưa có giọng đọc phù hợp. Hãy bật dịch vụ giọng đọc hoặc chọn giọng khác.', owner)
}

async function follow(owner, index) {
  if (owner !== listenOwner || !session) return
  if (session.chapter != null) {
    speech = { chapter: session.chapter, sentence: index }
    saveSoon()
  }
  const mine = ++followTicket
  const location = session.locations[index]
  if (!location) {
    spoken = null
    clearHighlight()
    return
  }
  if (!pageData || pageData.page !== location.page || pageData.type !== 'text') {
    await loadPage(location.page, 0, false)
    if (mine !== followTicket || owner !== listenOwner) return
    if (!pageData || pageData.page !== location.page) return
  }
  spoken = {
    index,
    page: location.page,
    from: location.from,
    to: location.to,
    sentence: session.sentences[index],
    words: null,
    word: 0,
    article: null,
  }
  const article = paper.querySelector('[data-page="' + location.page + '"] article')
  if (article) showSentence(article)
}

async function advance(owner) {
  if (owner !== listenOwner || !session) return
  const done = session
  if (done.chapter == null) {
    const pages = pageData?.pages || 0
    if (done.page + 1 < pages) {
      const loaded = await safeSpeech(owner, { chapter: null, page: done.page + 1 })
      if (owner === listenOwner) play(owner, loaded, 0)
      return
    }
    speakLine(greetEnd(), owner, () => stopListening())
    return
  }
  const rows = chapterState().items
  if (done.chapter + 1 < rows.length) {
    const next = done.chapter + 1
    const loaded = await safeSpeech(owner, { chapter: next })
    if (owner !== listenOwner || !loaded) return
    speakLine(greetChapter(rows[next], next), owner, () => play(owner, loaded, 0))
    return
  }
  speakLine(greetEnd(), owner, () => stopListening())
}

async function startListening(options = {}) {
  if (!tts.supported) {
    saved.textContent = 'Trình duyệt này không đọc thành tiếng được.'
    return
  }
  if (!current || !pageData) return
  if (!currentVoice()) {
    saved.textContent = 'Chưa có giọng đọc. Hãy bật dịch vụ giọng đọc VieNeu hoặc chọn giọng trong Cài đặt.'
    return
  }
  if (pageData.type !== 'text') {
    saved.textContent = 'Trang này là ảnh, không có chữ để đọc.'
    return
  }
  stopListening()
  const owner = ++listenOwner
  setListenBar(true)
  setPaused(false)
  const rows = chapterState().items
  const mark = marks[key()] || {}
  const page = options.fromPage ?? pageData.page
  const fresh = page === 0 && offset() < 0.005
  const state = chapterState()
  let chapter = null
  let greeting = ''
  let mode = 'start'
  let wanted = 0
  if (rows.length) {
    const onPage = rows.findIndex((row) => row.page === page)
    const byPage = onPage >= 0 ? onPage : rows.findLastIndex((row) => row.page < page)
    const here = Math.max(0, state.active >= 0 && options.fromPage == null ? state.active : byPage)
    if (options.chapter != null && rows[options.chapter]) {
      chapter = options.chapter
      greeting = greetChapter(rows[chapter], chapter)
    } else if (options.fromHere || options.fromOffset != null) {
      chapter = here
      mode = 'offset'
    } else if (Number.isInteger(mark.speechChapter) && rows[mark.speechChapter] && mark.speechChapter === here) {
      chapter = mark.speechChapter
      wanted = mark.speechSentence || 0
      mode = 'sentence'
      greeting = greetContinue(rows[chapter], chapter)
    } else if (fresh) {
      chapter = 0
      greeting = greetNew()
    } else {
      chapter = here
      mode = 'offset'
      greeting = greetContinue(rows[chapter], chapter)
    }
  } else if (options.fromHere || options.fromOffset != null) {
    mode = 'offset'
  } else if (fresh) {
    greeting = greetNew()
  } else {
    mode = 'offset'
    greeting = greetContinue(null)
  }
  const target = rows.length ? { chapter } : { chapter: null, page }
  const loaded = await safeSpeech(owner, target)
  if (!loaded || owner !== listenOwner) return
  let index = 0
  if (mode === 'sentence') index = wanted >= loaded.sentences.length ? 0 : wanted
  else if (mode === 'offset') {
    const at = options.fromOffset != null ? options.fromOffset : Math.round(offset() * (pageData?.text?.length || 0))
    const found = loaded.locations.findIndex((loc) => loc && (loc.page > page || (loc.page === page && loc.to > at)))
    if (found >= 0) index = found
    else {
      let lastFound = -1
      loaded.locations.forEach((loc, i) => {
        if (loc) lastFound = i
      })
      index = lastFound < 0 ? 0 : lastFound
    }
  }
  if (greeting) speakLine(greeting, owner, () => play(owner, loaded, index))
  else play(owner, loaded, index)
}

function selectionRange() {
  const selection = window.getSelection()
  if (!selection || selection.isCollapsed || !selection.rangeCount || !pageData) return null
  const range = selection.getRangeAt(0)
  const host = (range.commonAncestorContainer.nodeType === 1
    ? range.commonAncestorContainer
    : range.commonAncestorContainer.parentElement
  )?.closest('#paper article')
  const page = host?.closest('[data-page]')?.dataset.page
  if (!host || page == null) return null
  const before = document.createRange()
  before.selectNodeContents(host)
  before.setEnd(range.startContainer, range.startOffset)
  const from = before.toString().length
  const to = from + range.toString().length
  if (to - from < 2) return null
  return { range, from, page: Number(page) }
}

function placeSelectionButton() {
  const found = current ? selectionRange() : null
  if (!found) {
    selectionButton.hidden = true
    return
  }
  const box = found.range.getBoundingClientRect()
  const area = $('#reading-area').getBoundingClientRect()
  selectionButton.dataset.from = String(found.from)
  selectionButton.dataset.page = String(found.page)
  selectionButton.hidden = false
  selectionButton.style.left = Math.max(4, Math.min(area.width - 170, box.left - area.left + box.width / 2 - 70)) + 'px'
  selectionButton.style.top = Math.max(4, box.top - area.top - 46) + 'px'
}

function scale(delta = 0) {
  const image = pageData?.type === 'image'
  const pos = offset()
  const level = Math.max(0, Math.min(9, (image ? imageSize : textSize) + delta))
  if (image) imageSize = level
  else textSize = level
  store(image ? 'imageSize' : 'readSize', level)
  paper.style.setProperty('--text-zoom', 'var(--zoom-' + textSize + ')')
  paper.style.setProperty('--zoom', 'var(--zoom-' + imageSize + ')')
  paper.style.setProperty(
    '--zoom-factor',
    parseFloat(getComputedStyle(paper).getPropertyValue('--zoom-' + imageSize)) / 100,
  )
  $('#decrease').disabled = level === 0
  $('#increase').disabled = level === 9
  if (delta) {
    restore(pos)
    updateStream()
  }
}
function fallback(data) {
  const messages = {
    encrypted: 'Tệp này được mã hóa. Hãy chọn một bản khác để đọc.',
    link: 'Đây là liên kết đến trang đọc bên ngoài.',
    invalid: 'Không mở được bản sách này.',
    too_large: 'Tệp quá lớn để đọc trong ứng dụng.',
  }
  const box = el(
    'div',
    'notice',
    el('p', '', messages[data.reason] || 'Định dạng này cần mở bằng Google Drive.'),
  )
  const alt = current.alternative
  if (alt && alt.id !== current.id)
    box.append(button('primary', () => openBook(alt, alt.name, onExit, null, true), 'Đọc bản EPUB'))
  const link = el('a', '', data.url ? 'Mở trang đọc' : 'Mở trên Drive', icon('external-link'))
  link.href = data.url || 'https://drive.google.com/file/d/' + current.id + '/view'
  link.target = '_blank'
  link.rel = 'noopener noreferrer'
  const note = el('input')
  note.id = 'note'
  note.placeholder = 'Ví dụ: Chương 3, trang 15'
  note.maxLength = 500
  note.value = marks[key()]?.position || ''
  note.oninput = () => {
    clearTimeout(pending)
    pending = setTimeout(save, 400)
  }
  const label = el('label', '', 'Ghi lại vị trí đọc từ trang bên ngoài')
  label.htmlFor = note.id
  box.append(link, label, note)
  paper.replaceChildren(box)
  saved.textContent = note.value ? 'Đã lưu · ' + note.value : ''
}
function activate(data, jump) {
  $('#pager').hidden = false
  $('#number').value = data.page + 1
  $('#number').max = data.pages
  $('#total').textContent = '/ ' + data.pages
  $('#prev-page').disabled = data.page === 0
  $('#next-page').disabled = data.page + 1 >= data.pages
  $('#original').hidden = !data.canOriginal && !data.original
  $('#original').textContent = data.original ? 'Dạng chữ' : 'Bản gốc'
  pageData = data
  scale()
  locate(data, jump)
  if (!listenBar.hidden && spoken && spoken.page === data.page) {
    const article = paper.querySelector('[data-page="' + data.page + '"] article')
    if (article) showSentence(article)
  }
}
async function loadPage(page, pos = 0, original = false, jump = null, legacy = false) {
  stopStream()
  locate(null)
  const owner = ++ticket
  clearTimeout(pending)
  pageData = null
  $('#pager').hidden = $('#original').hidden = true
  $('#decrease').disabled = $('#increase').disabled = true
  paper.textContent = 'Đang mở sách…'
  saved.textContent = ''
  try {
    const first = await fetchPage(current.id, page, original)
    const { data } = first
    if (owner !== ticket) return
    if (data.type === 'fallback') {
      $('#contents').hidden = $('#contents-toggle').hidden = true
      paper.inert = false
      fallback(data)
      pageData = data
      return
    }
    beginStream(current.id, first, activate, pos, legacy, jump)
    saved.textContent = 'Tự động lưu vị trí đọc'
    indexBook(
      current,
      (row) => {
        if (!pageData) return
        stopListening()
        save()
        loadPage(row.page, 0, row.start ? false : pageData.original, row)
      },
      (index) => startListening({ chapter: index }),
    )
    paper.focus({ preventScroll: true })
    save()
  } catch (e) {
    if (owner !== ticket) return
    retry(paper, e, () => loadPage(page, pos, original, jump, legacy))
    const link = el('a', 'outline', 'Mở trên Drive', icon('external-link'))
    link.href = 'https://drive.google.com/file/d/' + current.id + '/view'
    link.target = '_blank'
    link.rel = 'noopener'
    paper.append(link)
  }
}
export async function openBook(file, title, exit, alternative, replace = false) {
  stopStream()
  stopListening()
  if (!replace) {
    previousFocus = window.scrollY
    history.pushState({ reader: true, fileId: file.id }, '', '#doc-sach')
  }
  if (replace && history.state?.reader)
    history.replaceState({ reader: true, fileId: file.id }, '', '#doc-sach')
  const owner = ++ticket
  clearChapters()
  onExit = exit
  current = { ...file, alternative }
  pageData = null
  $('#header').hidden = $('#home').hidden = true
  $('#reader').hidden = false
  $('#book-title').textContent = title
  $('#pager').hidden = $('#original').hidden = true
  $('#decrease').disabled = $('#increase').disabled = true
  saved.textContent = ''
  paper.textContent = 'Đang tìm trang đã đọc…'
  await saving
  await syncMarks()
  if (owner !== ticket) return
  const mark = marks[key()]
  speech = Number.isInteger(mark?.speechChapter) ? { chapter: mark.speechChapter, sentence: mark.speechSentence || 0 } : null
  const legacy = Number(String(mark?.position || '').match(/trang\s*(\d+)/i)?.[1] || 1) - 1
  loadPage(
    mark?.page ?? Math.max(0, legacy),
    mark?.offset || 0,
    mark?.original || false,
    null,
    !mark?.continuous,
  )
}
function turn(page, original = pageData?.original, pos = 0) {
  if (!pageData || page < 0 || page >= pageData.pages) return
  stopListening()
  save()
  loadPage(page, pos, original)
}
function close() {
  if (!current) return
  stopListening()
  save()
  ticket++
  stopStream()
  clearChapters()
  current = null
  pageData = null
  $('#reader').hidden = true
  $('#home').hidden = $('#header').hidden = false
  paper.replaceChildren()
  window.scrollTo(0, previousFocus)
  onExit()
}
$('#back').onclick = () => (history.state?.reader ? history.back() : close())
window.addEventListener('popstate', close)
window.addEventListener('pagehide', () => save())
document.addEventListener('visibilitychange', () => {
  if (document.hidden) save()
})
paper.onscroll = () => {
  updateStream()
  updateChapter()
  selectionButton.hidden = true
  clearTimeout(pending)
  if (pageData) pending = setTimeout(() => save(), 400)
}
$('#prev-page').onclick = () => turn(pageData.page - 1)
$('#next-page').onclick = () => turn(pageData.page + 1)
$('#jump').onsubmit = (e) => {
  e.preventDefault()
  turn(Number($('#number').value) - 1)
}
$('#increase').onclick = () => scale(1)
$('#decrease').onclick = () => scale(-1)
$('#original').onclick = () => turn(pageData.page, !pageData.original, offset())
document.addEventListener('keydown', (e) => {
  if (current && e.key === 'Escape' && dismiss()) return
  if (!current || ['INPUT', 'SELECT'].includes(e.target.tagName)) return
  if (e.key === 'Escape') $('#back').click()
  if (!pageData?.pages) return
  if (e.key === 'ArrowRight') turn(pageData.page + 1)
  if (e.key === 'ArrowLeft') turn(pageData.page - 1)
})
$('#listen').onclick = () => { const ctx = tts.audioContext(); if (ctx.state === 'suspended') ctx.resume().catch(() => {}); return listening ? stopListening() : startListening() }
$('#listen-toggle').onclick = () => {
  if (!session) return
  if (tts.paused()) {
    tts.resume()
    setPaused(false)
  } else {
    tts.pause()
    setPaused(true)
  }
}
$('#listen-stop').onclick = () => stopListening()
$('#listen-rate').onchange = (event) => {
  const rate = Number(event.target.value) || 1
  store(rateKey, rate)
  tts.setRate(rate)
}
$('#listen-voice').onchange = (event) => {
  store(voiceKey, event.target.value)
  const ss = $('#settings-voice')
  if (ss) ss.value = event.target.value
  tts.setVoice(currentVoice())
}
const settingsVoice = $('#settings-voice')
if (settingsVoice) {
  settingsVoice.onchange = (event) => {
    store(voiceKey, event.target.value)
    const ls = $('#listen-voice')
    if (ls) ls.value = event.target.value
    const option = tts.catalog().find((o) => o.key === event.target.value)
    if (option) tts.setVoice(option)
  }
}
const rateSelect = $('#listen-rate')
rateSelect.value = String(stored(rateKey, 1))
if (!rateSelect.value) rateSelect.value = '1'
if (tts.supported) tts.onVoices(loadVoices)
let selectionFrame = 0
document.addEventListener('selectionchange', () => {
  cancelAnimationFrame(selectionFrame)
  selectionFrame = requestAnimationFrame(placeSelectionButton)
})
selectionButton.onclick = () => {
  const from = Number(selectionButton.dataset.from)
  const fromPage = Number(selectionButton.dataset.page)
  selectionButton.hidden = true
  window.getSelection()?.removeAllRanges()
  startListening({ fromOffset: from, fromPage })
}
