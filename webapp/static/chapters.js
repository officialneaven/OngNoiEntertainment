import { $, api, button, el, icon, retry } from './ui.js'
import { offset, restore, updateStream } from './stream.js'

const panel = $('#contents'),
  list = $('#chapters'),
  filter = $('#chapter-filter')
const toggle = $('#contents-toggle'),
  paper = $('#paper')
const small = matchMedia(
  '(max-width:' + getComputedStyle(document.documentElement).getPropertyValue('--screen-compact') + ')',
)
let items = [],
  active = -1,
  current,
  go,
  hear,
  page,
  targets = [],
  nodes = []
const clean = (s) => s.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '').replaceAll('đ', 'd')
function reveal() {
  const node = nodes[active]
  if (node && !panel.hidden && !node.hidden) node.scrollIntoView({ block: 'nearest' })
}
function show(open) {
  open = small.matches ? open : true
  const previous = offset()
  panel.hidden = !open
  toggle.setAttribute('aria-expanded', open)
  paper.inert = small.matches && open
  if (!small.matches) {
    restore(previous)
    updateStream()
  }
  if (open) reveal()
}
function togglePanel() {
  if (!small.matches) return
  const open = panel.hidden
  show(open)
  if (!open) toggle.focus()
}
toggle.onclick = togglePanel
small.onchange = () => show(!small.matches)
export function dismiss() {
  if (!small.matches || panel.hidden) return false
  togglePanel()
  return true
}
function pick(index) {
  const row = items[index]
  if (!row || !page) return
  if (small.matches) show(false)
  filter.value = ''
  search()
  go(row)
}
$('#prev-chapter').onclick = () => pick(active - 1)
$('#next-chapter').onclick = () => pick(active + 1)
function listenChapter(index) {
  if (small.matches) show(false)
  filter.value = ''
  search()
  hear?.(index)
}
export function chapterState() {
  return { items, active }
}
function search() {
  const term = clean(filter.value.trim())
  let count = 0
  nodes.forEach((node, index) => {
    const row = items[index]
    node.hidden =
      term !== '' &&
      (/^\d+$/.test(term)
        ? Number(term) !== Number(row.number ?? row.label?.split(' ').at(-1))
        : !node.dataset.key.includes(term))
    if (!node.hidden) count++
  })
  $('#chapter-count').textContent = count
  $('#no-chapter').hidden = count > 0
}
filter.oninput = search
filter.onkeydown = (e) => {
  if (e.key === 'Enter') pick(nodes.findIndex((n) => !n.hidden))
}
export function updateChapter() {
  if (!page || !items.length || paper.hidden) return
  const top = paper.getBoundingClientRect().top + parseFloat(getComputedStyle(paper).paddingTop) + 1
  const bottom = page.page + 1 === page.pages && paper.scrollHeight - paper.clientHeight - paper.scrollTop < 2
  let index = items.findLastIndex((row) => row.page < page.page)
  for (const { i, mark } of targets) {
    if (!items[i].start || !mark || mark.getBoundingClientRect().top <= top || bottom) index = i
  }
  if (index === active) return
  nodes[active]?.removeAttribute('aria-current')
  active = index
  nodes[active]?.setAttribute('aria-current', 'true')
  $('#prev-chapter').disabled = active <= 0
  $('#next-chapter').disabled = active >= items.length - 1
  reveal()
}
export function locate(data, jump) {
  page = data
  targets = []
  if (!data) return
  const article = paper.querySelector('[data-page="' + data.page + '"] article')
  const chars = Array.from(data.text || '')
  const fragment = document.createDocumentFragment()
  let cursor = 0
  items.forEach((row, i) => {
    if (row.page !== data.page) return
    const start = row.start
    let mark
    if (article && start >= cursor && start < chars.length) {
      fragment.append(chars.slice(cursor, start).join(''))
      const end = chars.indexOf('\n', start)
      cursor = end < 0 ? chars.length : end
      mark = el('span', 'chapter-heading', chars.slice(start, cursor).join(''))
      mark.dataset.heading = start
      fragment.append(mark)
    }
    targets.push({ i, mark })
  })
  if (article && cursor) {
    fragment.append(chars.slice(cursor).join(''))
    article.replaceChildren(fragment)
  }
  if (jump) {
    const mark = targets.find((t) => items[t.i] === jump)?.mark
    if (mark && jump.start)
      paper.scrollTop +=
        mark.getBoundingClientRect().top -
        paper.getBoundingClientRect().top -
        parseFloat(getComputedStyle(paper).paddingTop)
  }
  updateChapter()
}
export function clearChapters() {
  current = null
  items = []
  nodes = []
  active = -1
  page = null
  targets = []
  filter.value = ''
  $('#chapter-count').textContent = ''
  filter.hidden = $('#chapter-steps').hidden = true
  list.textContent = 'Đang tìm các chương…'
  toggle.hidden = false
  show(!small.matches)
}
export async function indexBook(file, onJump, onListen) {
  if (current === file) return
  current = file
  go = onJump
  hear = onListen
  try {
    const data = await api('drive/file/' + file.id + '/chapters')
    if (current !== file) return
    items = data
    if (!items.length) {
      list.textContent = 'Sách này chưa có mục lục nhận diện được. Ông có thể chuyển theo trang.'
      show(!small.matches)
      return
    }
    nodes = items.map((row, i) => {
      const btn = button('chapter', () => pick(i))
      const heading = el(
        'span',
        'chapter-meta',
        row.label || 'Mục ' + (i + 1),
        el('small', '', 'Trang ' + (row.page + 1)),
      )
      btn.append(heading)
      if (row.title) btn.append(el('span', '', row.title))
      btn.dataset.key = clean([row.label, row.title].join(' '))
      const speaker = button('chapter-hear outline square', () => listenChapter(i), icon('volume-2'))
      const label = 'Nghe ' + ([row.label, row.title].filter(Boolean).join(' ') || 'mục ' + (i + 1))
      speaker.setAttribute('aria-label', label)
      speaker.title = label
      return el('div', 'chapter-row', btn, speaker)
    })
    const empty = el('p', 'status', 'Không tìm thấy chương.')
    empty.id = 'no-chapter'
    list.replaceChildren(...nodes, empty)
    filter.hidden = $('#chapter-steps').hidden = false
    $('#prev-chapter').disabled = true
    $('#next-chapter').disabled = false
    search()
    locate(page)
  } catch (e) {
    if (current === file)
      retry(list, e, () => {
        current = null
        indexBook(file, onJump)
      })
  }
}
