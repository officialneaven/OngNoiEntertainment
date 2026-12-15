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
export function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  const use = document.createElementNS(svg.namespaceURI, 'use')
  use.setAttribute('href', '/static/icons.svg#' + name)
  svg.setAttribute('class', 'icon')
  svg.setAttribute('aria-hidden', 'true')
  svg.append(use)
  return svg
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
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    throw Error(typeof error?.detail === 'string' ? error.detail : 'Chưa tải được dữ liệu.')
  }
  return response.json()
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
