import { api, el, button } from './ui.js'

const paper = document.querySelector('#paper')
const rect = (node) => node.getBoundingClientRect()
const top = () => rect(paper).top + parseFloat(getComputedStyle(paper).paddingTop)
const distance = (node) => rect(node).top - top()
let stream

export async function fetchPage(id, page, original) {
  const data = await api('drive/file/' + id + '/read?page=' + page + '&original=' + original)
  data.original = original
  const node = el('div', 'reader-page')
  node.dataset.page = data.page
  if (data.page + 1 === data.pages) node.classList.add('last-page')
  if (data.type === 'image') {
    const img = el('img')
    img.src = data.image
    img.alt = 'Trang ' + (data.page + 1)
    await img.decode()
    node.append(img)
  } else if (data.type === 'text') node.append(el('article', '', data.text))
  return { node, data }
}

// Keep the bookmark relative to the active page, independent of the buffer above it.
export function offset() {
  if (!stream) return 0
  const { node } = stream.active
  return Math.min(1, Math.max(0, -distance(node) / Math.max(1, rect(node).height)))
}
export function restore(pos, legacy = false) {
  if (!stream) return
  const { node } = stream.active
  const height = legacy ? Math.max(0, paper.scrollHeight - paper.clientHeight) : rect(node).height
  paper.scrollTop += distance(node) + pos * height
}
export function stopStream() {
  stream = null
}
export function beginStream(id, first, activate, pos, legacy, jump) {
  paper.replaceChildren(first.node)
  paper.scrollTo(0, 0)
  stream = { id, active: first, pages: [first], activate, pending: new Set(), errors: new Map() }
  activate(first.data, jump)
  if (!jump) restore(pos, legacy)
  // A saved point or heading near the end may initially lack content below it.
  const anchor = jump && first.node.querySelector('[data-heading="' + jump.start + '"]')
  const target = anchor
    ? rect(anchor).top - rect(first.node).top
    : legacy
      ? pos * Math.max(0, paper.scrollHeight - paper.clientHeight)
      : pos * rect(first.node).height
  if (target > paper.scrollTop + 1) stream.target = target
  updateStream()
}

function keepPlace(change) {
  const node = stream.active.node
  const before = rect(node).top
  change()
  paper.scrollTop += rect(node).top - before
}

async function extend(s, dir) {
  if (s.pending.has(dir) || s.errors.has(dir)) return
  const edge = dir < 0 ? s.pages[0] : s.pages.at(-1)
  const page = edge.data.page + dir
  if (page < 0 || page >= edge.data.pages || Math.abs(page - s.active.data.page) > 5) return
  s.pending.add(dir)
  try {
    const entry = await fetchPage(s.id, page, edge.data.original)
    if (s !== stream || !edge.node.isConnected) return
    if (entry.data.page !== page || entry.data.type === 'fallback') throw Error()
    if (dir < 0) {
      keepPlace(() => {
        s.pages.unshift(entry)
        paper.prepend(entry.node)
      })
    } else {
      s.pages.push(entry)
      paper.append(entry.node)
      if (s.target != null) {
        paper.scrollTop += distance(s.active.node) + s.target
        if (-distance(s.active.node) >= s.target - 1) delete s.target
      }
    }
  } catch {
    if (s !== stream || !edge.node.isConnected) return
    const retry = button(
      'outline',
      () => {
        keepPlace(() => retry.remove())
        s.errors.delete(dir)
        extend(s, dir)
      },
      'Tải lại trang ' + (page + 1),
    )
    s.errors.set(dir, retry)
    keepPlace(() => (dir < 0 ? paper.prepend(retry) : paper.append(retry)))
  } finally {
    s.pending.delete(dir)
  }
  if (s === stream) updateStream()
}

export function updateStream() {
  const s = stream
  if (!s) return
  const active = s.pages.findLast((p) => distance(p.node) <= 1) || s.pages[0]
  if (active !== s.active) {
    s.active = active
    delete s.target
    s.activate(active.data)
  }
  // Trim only offscreen pages. Compensate explicitly for insertions/removals above.
  const viewport = rect(paper)
  const margin = viewport.height
  const first = () => rect(s.pages[0].node)
  const last = () => rect(s.pages.at(-1).node)
  if (first().bottom < viewport.top - 2 * margin) {
    keepPlace(() => {
      s.errors.get(-1)?.remove()
      s.errors.delete(-1)
      while (s.pages[0] !== active && first().bottom < viewport.top - 2 * margin)
        s.pages.shift().node.remove()
    })
  }
  if (last().top > viewport.bottom + 2 * margin) {
    s.errors.get(1)?.remove()
    s.errors.delete(1)
    while (s.pages.at(-1) !== active && last().top > viewport.bottom + 2 * margin) s.pages.pop().node.remove()
  }
  if (first().top > viewport.top - margin) extend(s, -1)
  if (last().bottom < viewport.bottom + margin) extend(s, 1)
}
