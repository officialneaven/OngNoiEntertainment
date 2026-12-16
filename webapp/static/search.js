import { $, el, button, icon, api, retry, skeletonRows } from './ui.js'
import { marks } from './reader.js'
import { bookName, addToShelf } from './books.js'
import { startTime, timeLabel, savedVideos, watchKey } from './recent.js'

export function setupSearch(select, search = (term) => api('search?q=' + encodeURIComponent(term))) {
  const form = $('#search'),
    input = $('#query'),
    panel = $('#suggestions'),
    matches = $('#matches')
  const status = $('#search-status'),
    more = $('#more-matches')
  let timer,
    version = 0,
    files = [],
    limit = 12,
    active = -1
  function close() {
    clearTimeout(timer)
    version++
    panel.hidden = true
    input.setAttribute('aria-expanded', 'false')
    input.removeAttribute('aria-activedescendant')
  }
  function pick(file) {
    close()
    input.value = ''
    input.blur()
    select(file)
  }
  function progress(file) {
    if (file.source === 'book') return marks['book_' + file.id]
    return startTime(file) ? savedVideos[watchKey(file)] : null
  }
  function row(file, i) {
    const book = file.source === 'book'
    const pos = book ? progress(file)?.position : startTime(file) ? timeLabel(startTime(file)) : ''
    const source = book
      ? (file.personal ? 'Tủ sách' : 'Kho sách') +
        ' · ' +
        file.name.split('.').pop().toUpperCase().slice(0, 5)
      : file.source === 'youtube'
        ? 'Video YouTube'
        : 'Video Drive'
    const meta = source + (pos ? ' · Tiếp tục từ ' + pos : ' · Từ đầu')
    const caption = el('span', 'label', book ? bookName(file) : file.name, el('small', '', meta))
    const btn = button(
      'match',
      () => pick(file),
      icon(book ? 'book-open' : 'circle-play'),
      caption,
      icon('chevron-right'),
    )
    btn.id = 'match-' + i
    btn.setAttribute('role', 'option')
    const wrap = el('div', 'suggestion', btn)
    if (book && !file.personal) {
      const add = button(
        'square',
        async () => {
          add.disabled = true
          try {
            await addToShelf(file)
            add.replaceChildren(icon('check'))
            add.title = add.ariaLabel = 'Đã thêm vào tủ'
            file.personal = true
          } catch (e) {
            add.disabled = false
            status.textContent = e.message
          }
        },
        icon('book-plus'),
      )
      add.title = add.ariaLabel = 'Thêm vào tủ'
      wrap.append(add)
    }
    return wrap
  }
  function render(data) {
    files = [...new Map(data.files.map((f) => [watchKey(f), f])).values()]
    files.sort(
      (a, b) =>
        (progress(b)?.updated || 0) - (progress(a)?.updated || 0) ||
        Number(!!b.personal) - Number(!!a.personal),
    )
    active = -1
    matches.replaceChildren(...files.slice(0, limit).map(row))
    more.hidden = files.length <= limit
    status.textContent =
      (files.length ? files.length + ' kết quả' : 'Chưa tìm thấy') +
      (data.indexing ? ' · Đang tìm thêm…' : data.partial ? ' · Chưa tải hết thư viện' : '')
  }
  async function query(id, term) {
    try {
      const data = await search(term)
      if (id !== version) return
      if (active < 0 && !matches.contains(document.activeElement)) render(data)
      if (data.indexing) timer = setTimeout(() => query(id, term), 2200)
    } catch (e) {
      if (id === version) retry(status, e, () => query(id, term))
    }
  }
  function schedule() {
    close()
    const term = input.value.trim()
    if (!term) return
    const id = version
    panel.hidden = false
    input.setAttribute('aria-expanded', 'true')
    status.textContent = 'Đang tìm…'
    matches.replaceChildren(skeletonRows(3))
    more.hidden = true
    files = []
    active = -1
    limit = 12
    panel.scrollTop = 0
    timer = setTimeout(() => query(id, term), 180)
  }
  input.oninput = schedule
  input.onfocus = schedule
  more.onclick = () => {
    matches.append(...files.slice(limit, limit + 24).map((f, i) => row(f, i + limit)))
    limit += 24
    more.hidden = files.length <= limit
  }
  form.onsubmit = (e) => {
    e.preventDefault()
    if (panel.hidden) schedule()
    else if (files.length) pick(files[Math.max(0, active)])
  }
  form.onkeydown = (e) => {
    if (e.key === 'Escape') {
      close()
      input.blur()
      return
    }
    if (!['ArrowDown', 'ArrowUp'].includes(e.key) || !files.length || panel.hidden) return
    e.preventDefault()
    matches.children[active]?.firstChild.removeAttribute('aria-selected')
    active = Math.min(matches.children.length - 1, Math.max(0, active + (e.key === 'ArrowDown' ? 1 : -1)))
    const node = matches.children[active].firstChild
    input.setAttribute('aria-activedescendant', node.id)
    node.setAttribute('aria-selected', 'true')
    node.scrollIntoView({ block: 'nearest' })
  }
  document.addEventListener('pointerdown', (e) => {
    if (!form.contains(e.target)) close()
  })
  form.addEventListener('focusout', (e) => {
    if (e.relatedTarget && !form.contains(e.relatedTarget)) close()
  })
}
