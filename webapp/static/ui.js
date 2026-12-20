import { startSync, track } from './sync.js'

export const $ = (selector) => document.querySelector(selector)
export const staticSite = document.documentElement.hasAttribute('data-static')
export const all = (selector) => [...document.querySelectorAll(selector)]
export function el(tag, cls = '', ...children) {
  const node = document.createElement(tag)
  if (cls) node.className = cls
  node.append(...children)
  return node
}
export function button(cls, action, ...children) {
  const node = el('button', cls, ...children)
  node.type = 'button'
  node.onclick = action
  return node
}
// One keyboard stop per group, with automatic activation and wraparound.
export function tabList(panel, label, options, active, onChange) {
  const list = el('div', 'tab-list')
  list.setAttribute('role', 'tablist')
  list.setAttribute('aria-label', label)
  panel.setAttribute('role', 'tabpanel')
  panel.tabIndex = 0
  function select(key) {
    for (const tab of list.children) {
      const selected = tab.dataset.key === key
      tab.setAttribute('aria-selected', String(selected))
      tab.tabIndex = selected ? 0 : -1
      if (selected) panel.setAttribute('aria-labelledby', tab.id)
    }
  }
  options.forEach(([key, text], index) => {
    const tab = button('', () => {
      if (tab.getAttribute('aria-selected') === 'true') return
      select(key)
      onChange(key)
    }, text)
    tab.id = panel.id + '-tab-' + index
    tab.dataset.key = key
    tab.setAttribute('role', 'tab')
    tab.setAttribute('aria-controls', panel.id)
    tab.onkeydown = (event) => {
      const n = options.length
      const next = { ArrowLeft: (index + n - 1) % n, ArrowRight: (index + 1) % n, Home: 0, End: n - 1 }[event.key]
      if (next === undefined) return
      event.preventDefault()
      list.children[next].focus()
      list.children[next].click()
    }
    list.append(tab)
  })
  select(active)
  return list
}

export function icon(name) {
  const weather = name.startsWith('weather-')
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  const use = document.createElementNS(svg.namespaceURI, 'use')
  use.setAttribute('href', (weather ? '/static/weather.svg#' : '/static/icons.svg#') + name)
  svg.setAttribute('class', weather ? 'icon icon-weather' : 'icon')
  svg.setAttribute('aria-hidden', 'true')
  svg.append(use)
  return svg
}

export function skeletonLines(count = 3) {
  const wrap = el('div', 'skeleton-stack')
  for (let i = 0; i < count; i++)
    wrap.append(el('span', 'skeleton skeleton-line' + (count > 1 && i === count - 1 ? ' short' : '')))
  return wrap
}
export function skeletonRows(count = 6) {
  const wrap = el('div', 'skeleton-stack')
  for (let i = 0; i < count; i++)
    wrap.append(
      el(
        'div',
        'skeleton-row',
        el('span', 'skeleton skeleton-thumb'),
        el('span', 'skeleton-grow', el('span', 'skeleton skeleton-line'), el('span', 'skeleton skeleton-line short')),
      ),
    )
  return wrap
}
export function skeletonCards(count = 4) {
  const grid = el('div', 'skeleton-grid card-grid')
  for (let i = 0; i < count; i++)
    grid.append(
      el(
        'div',
        'skeleton-card content-card',
        el('span', 'skeleton skeleton-line'),
        el('span', 'skeleton skeleton-line short'),
        el('span', 'skeleton skeleton-line micro'),
      ),
    )
  return grid
}

export function stored(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(key)) ?? fallback
  } catch {
    return fallback
  }
}
export function store(key, value) {
  try {
    const previous = staticSite ? stored(key, null) : null
    localStorage.setItem(key, JSON.stringify(value))
    if (staticSite) track(key, previous, value)
    return true
  } catch {
    return false
  }
}
export function selected(node, active) {
  node.classList.toggle('active', active)
  node.setAttribute('aria-pressed', String(active))
}
export async function api(path, options = {}) {
  let response
  try {
    let url = '/api/' + path
    if (staticSite) {
      const [route, query] = path.split('?')
      const params = new URLSearchParams(query)
      params.set('path', route)
      url = route === 'playlists' ? '/static/youtube.json' : '/api/library?' + params
    }
    response = await fetch(url, options)
  } catch {
    throw Error('Mất kết nối với máy chủ.')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) throw Error(typeof data?.detail === 'string' ? data.detail : 'Chưa tải được dữ liệu.')
  if (/^playlists(\?|$)/.test(path)) return data.filter((playlist) => !playlist.hidden)
  return data
}
export const folder = (id) => api('drive/list?folder_id=' + encodeURIComponent(id))
export function retry(target, error, action) {
  target.replaceChildren(el('p', '', error.message), button('outline', action, icon('refresh-cw'), 'Thử lại'))
}
export function collapse() {
  all('.side-head:not(:disabled)').forEach((b) => b.setAttribute('aria-expanded', 'false'))
  window.scrollTo(0, 0)
}

if (staticSite) await startSync().catch(() => {})
