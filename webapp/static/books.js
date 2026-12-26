import { rail } from './recent.js'
import { $, all, button, icon, api, folder, el, retry, selected, collapse, staticSite, stored, store, skeletonCards, skeletonLines } from './ui.js'
import { openBook, marks, syncMarks } from './reader.js'

let roots,
  path = [],
  request = 0,
  results = [],
  shown = 0,
  categories = [],
  shelf = staticSite ? stored('shelf', []) : [],
  mine = []
const grid = $('#grid')
const folders = $('#folders')
const title = $('#heading')
const status = $('#results')
const key = (file) => 'book_' + file.id
export function bookName(file) {
  return file.name
    .replace(/wikisource\.org.*\.url$/i, '')
    .replace(/\.[a-z0-9]{2,5}$/i, '')
    .replace(/^Lieu Trai Chi Di/i, 'Liêu Trai Chí Dị')
    .replace('Bo Tung Linh', 'Bồ Tùng Linh')
}
const kind = (file) => (file.name.includes('.') ? file.name.split('.').pop().toUpperCase() : 'Tài liệu')
const personal = () => path[0]?.id === roots.mine
const pinned = (file) => shelf.some((f) => f.id === file.id || f.originalId === file.id)

window.addEventListener('sync-data', ({ detail }) => {
  if (detail.includes('shelf')) {
    shelf = stored('shelf', [])
    if (roots && personal() && path.length === 1)
      results = [...new Map([...mine, ...shelf].map((file) => [file.id, file])).values()]
  }
  if (roots && (detail.includes('shelf') || detail.includes('progress'))) {
    recentBooks()
    render(Math.max(24, shown))
  }
})

export async function addToShelf(file) {
  const value = staticSite ? file : (await api('shelf/' + file.id, { method: 'PUT' })).value
  if (!pinned(file)) shelf.push(value)
  if (staticSite) store('shelf', shelf)
  if (roots && personal() && path.length === 1 && !results.some((row) => row.id === file.id)) {
    results.unshift(value)
    render(shown + 1)
  } else if (results.length) render(shown)
}
export function resumeBook(file, replace = false) {
  const label = bookName(file)
  const alternative = [...mine, ...results].find(
    (other) => kind(other) === 'EPUB' && bookName(other).split(' - ')[0] === label.split(' - ')[0],
  )
  openBook(
    file,
    label,
    () => {
      if (results.length) render(shown)
      recentBooks()
      if (replace) history.replaceState(null, '', location.pathname)
    },
    alternative,
    replace,
  )
}
function recentBooks() {
  const books = Object.entries(marks)
    .filter(([k, v]) => k.startsWith('book_') && v?.name && v.position)
    .sort((a, b) => b[1].updated - a[1].updated)
    .map(([id, mark]) => {
      const file = { id: id.slice(5), name: mark.name }
      const pages = Number(mark.position.match(/[/] *([0-9]+)/)?.[1] || 0)
      const page = mark.page ?? 0
      const ratio = pages ? (page + (mark.offset || 0)) / pages : 0
      const cover = el('span', 'mini-book', icon('book-open'), el('span', '', kind(file).slice(0, 5)))
      return { title: bookName(file), meta: mark.position, art: cover, ratio, action: () => resumeBook(file) }
    })
    .filter((item) => item.ratio < 1)
  rail('#reading', 'Tiếp tục đọc', books.slice(0, 16))
}
function entry(file) {
  const card = el('div', file.isFolder ? 'entry panel' : 'entry content-card')
  const mark = marks[key(file)]
  const label = file.isFolder ? file.name : bookName(file)
  const open = () => (file.isFolder ? browse([...path, file]) : resumeBook(file))
  const type = file.isFolder ? 'folder' : kind(file) === 'URL' ? 'link-2' : mark ? 'book-marked' : 'book-open'
  const heading = button('open', open, icon(type), el('span', '', label))
  heading.title = label
  heading.id = 'item-' + file.id
  card.append(heading)
  if (file.isFolder) {
    heading.append(icon('chevron-right'))
    return card
  }
  card.append(el('small', '', kind(file) + (mark?.position ? ' · ' + mark.position : '')))
  const controls = el(
    'div',
    'actions',
    button('primary', open, mark ? 'Đọc' : 'Đọc', icon('chevron-right')),
  )
  if (!mine.some((f) => file.id === f.id)) {
    const pin = button('outline', async () => {
      const remove = pinned(file)
      pin.disabled = true
      try {
        if (!staticSite) {
          const entry = shelf.find((f) => f.id === file.id || f.originalId === file.id)
          const key = entry ? entry.id : file.id
          const res = await api('shelf/' + key, { method: remove ? 'DELETE' : 'PUT' })
          if (!remove && res?.value) shelf = [...shelf.filter((f) => f.id !== file.id && f.originalId !== file.id), res.value]
          else if (remove) shelf = shelf.filter((f) => f.id !== file.id && f.originalId !== file.id)
        } else {
          shelf = remove ? shelf.filter((f) => f.id !== file.id) : [...shelf, file]
        }
        if (staticSite) store('shelf', shelf)
        if (remove && personal()) {
          results = results.filter((f) => f.id !== file.id)
          render(shown)
        } else updatePin()
      } catch (e) {
        pin.textContent = 'Thử lại'
        status.textContent = e.message
      } finally {
        pin.disabled = false
      }
    })
    function updatePin() {
      pin.title = pin.ariaLabel = pinned(file) ? 'Xóa' : 'Thêm'
      pin.replaceChildren(
        icon(pinned(file) ? 'check' : 'book-plus'),
        el('span', '', pinned(file) ? 'Xóa' : 'Thêm'),
      )
    }
    updatePin()
    controls.append(pin)
  }
  card.append(controls)
  return card
}
function render(count = 24) {
  shown = Math.min(count, results.length)
  const visible = results.slice(0, shown)
  folders.replaceChildren(...visible.filter((file) => file.isFolder).map(entry))
  grid.replaceChildren(...visible.filter((file) => !file.isFolder).map(entry))
  $('#more').hidden = shown >= results.length
}
$('#more').onclick = () => {
  const first = shown
  const next = results.slice(first, first + 24)
  render(first + next.length)
  document.getElementById('item-' + next[0]?.id)?.focus()
}
function highlight() {
  selected($('#mine'), personal())
  selected($('#library'), !personal() && path.length === 1)
  all('#categories button').forEach((node, i) => selected(node, categories[i]?.id === path[1]?.id))
}
async function loadCategories() {
  $('#categories').replaceChildren(skeletonLines(4))
  try {
    categories = (await folder(roots.library))
      .filter((f) => f.isFolder)
      .sort(
        (a, b) =>
          Number(a.name.startsWith('[')) - Number(b.name.startsWith('[')) ||
          a.name.localeCompare(b.name, 'vi'),
      )
    $('#categories').replaceChildren(
      ...categories.map((f) => button('', () => browse([roots.shared, f]), icon('folder'), f.name)),
    )
    highlight()
  } catch (e) {
    retry($('#categories'), e, loadCategories)
  }
}
function browse(next) {
  path = next
  recentBooks()
  highlight()
  collapse()
  const up = $('#folder-up')
  up.hidden = path.length < 2
  up.title = up.hidden ? '' : 'Quay lại ' + path.at(-2).name
  up.onclick = () => browse(path.slice(0, -1))
  title.textContent = path.at(-1).name
  results = []
  folders.replaceChildren()
  grid.replaceChildren(...skeletonCards(8).children)
  status.textContent = ''
  $('#more').hidden = true
  loadResults(++request)
}
async function loadResults(ticket) {
  try {
    let files = await folder(path.at(-1).id)
    if (ticket !== request) return
    if (personal() && path.length === 1) {
      mine = files
      files = [...new Map([...mine, ...shelf].map((f) => [f.id, f])).values()]
    }
    const sorted = files
      .slice()
      .sort(
        (a, b) =>
          (marks[key(b)]?.updated || 0) - (marks[key(a)]?.updated || 0) ||
          Number(b.isFolder) - Number(a.isFolder),
      )
    results = sorted
    render()
    status.textContent = files.length ? '' : 'Thư mục trống.'
  } catch (e) {
    if (ticket !== request) return
    grid.replaceChildren()
    retry(status, e, () => browse(path))
  }
}
const uploadButton = $('#upload-book')
const uploadInput = $('#book-file')

function uploadOne(file) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', '/api/books?name=' + encodeURIComponent(file.name))
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.timeout = 15 * 60 * 1000
    xhr.upload.onprogress = (event) => {
      const percent = event.lengthComputable ? ' ' + Math.round((event.loaded / event.total) * 100) + '%' : ''
      status.textContent = 'Đang tải lên ' + file.name + percent
    }
    xhr.onload = () => {
      let data = null
      try {
        data = JSON.parse(xhr.responseText)
      } catch {}
      if (xhr.status >= 200 && xhr.status < 300 && data) resolve(data)
      else reject(new Error(data?.detail || 'Chưa tải lên được (' + xhr.status + ').'))
    }
    xhr.onerror = () => reject(new Error('Mất kết nối khi tải lên.'))
    xhr.ontimeout = () => reject(new Error('Tải lên quá lâu. Hãy thử lại.'))
    xhr.send(file)
  })
}

async function uploadFiles(files) {
  if (staticSite || !files.length) return
  uploadButton.disabled = true
  const uploaded = []
  const errors = []
  for (const file of files) {
    try {
      uploaded.push(await uploadOne(file))
    } catch (error) {
      errors.push(file.name + ': ' + error.message)
    }
  }
  uploadButton.disabled = false
  if (uploaded.length && roots) {
    try {
      shelf = await api('shelf')
    } catch {}
    if (personal() && path.length === 1) await loadResults(++request)
  }
  const parts = []
  if (uploaded.length) parts.push('Đã tải lên Sách của tôi: ' + uploaded.map((item) => item.name).join(', '))
  parts.push(...errors)
  if (parts.length) status.textContent = parts.join(' · ')
}

if (uploadButton && uploadInput) {
  uploadButton.hidden = uploadInput.hidden = staticSite
  uploadButton.onclick = () => uploadInput.click()
  uploadInput.onchange = () => {
    const files = [...uploadInput.files]
    uploadInput.value = ''
    uploadFiles(files)
  }
}

$('#mine').onclick = () => browse([roots.private])
$('#library').onclick = () => browse([roots.shared])
export async function showBooks() {
  if (roots) {
    await syncMarks()
    recentBooks()
    if (results.length) render(shown)
    return
  }
  status.replaceChildren(skeletonLines(2))
  folders.replaceChildren()
  grid.replaceChildren(...skeletonCards(8).children)
  $('#categories').replaceChildren(skeletonLines(4))
  $('#mine').disabled = $('#library').disabled = true
  try {
    const [sources, items] = await Promise.all([api('sources'), staticSite ? shelf : api('shelf'), syncMarks()])
    shelf = items
    roots = {
      ...sources,
      private: { id: sources.mine, name: 'Sách của tôi' },
      shared: { id: sources.library, name: 'Kho sách' },
    }
    $('#mine').disabled = $('#library').disabled = false
    browse([roots.private])
    loadCategories()
  } catch (e) {
    folders.replaceChildren()
    grid.replaceChildren()
    retry(status, e, showBooks)
  }
}
