import { clearChapters, indexBook, locate, updateChapter, dismiss } from './chapters.js'
import { $, el, button, icon, stored, store, api, retry, staticSite } from './ui.js'
import { beginStream, stopStream, fetchPage, offset, restore, updateStream } from './stream.js'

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
    updated: Date.now() / 1000,
  }
  const old = marks[id]
  if (
    old?.position === record.position &&
    old.original === record.original &&
    Math.abs(old.offset - record.offset) < 0.001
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
    indexBook(current, (row) => {
      if (!pageData) return
      save()
      loadPage(row.page, 0, row.start ? false : pageData.original, row)
    })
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
  save()
  loadPage(page, pos, original)
}
function close() {
  if (!current) return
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
  if (!current || e.target.tagName === 'INPUT') return
  if (e.key === 'Escape') $('#back').click()
  if (!pageData?.pages) return
  if (e.key === 'ArrowRight') turn(pageData.page + 1)
  if (e.key === 'ArrowLeft') turn(pageData.page - 1)
})
