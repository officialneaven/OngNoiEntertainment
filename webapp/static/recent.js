import { $, button, el, icon, api, stored, store, staticSite } from './ui.js'

export const savedVideos = stored('watching', {})
export const watchKey = (f) => f.source + '_' + f.id
export const unfinished = (v) => v?.duration > 0 && v.seconds > 0 && v.seconds < v.duration - 1
export const startTime = (f) => (unfinished(savedVideos[watchKey(f)]) ? savedVideos[watchKey(f)].seconds : 0)
export function timeLabel(seconds) {
  const t = Math.floor(seconds)
  return Math.floor(t / 60) + ':' + String(t % 60).padStart(2, '0')
}
let queued = Promise.resolve()
export async function syncVideo() {
  if (staticSite) return
  await queued
  try {
    const remote = await api('watching')
    for (const [key, mark] of Object.entries(remote)) {
      if (mark.updated >= (savedVideos[key]?.updated || 0)) savedVideos[key] = mark
    }
    store('watching', savedVideos)
  } catch {}
}
export function remember(file, seconds, duration, end = false) {
  if (!file || !Number.isFinite(duration) || duration <= 0 || (!end && !(seconds > 0))) return
  const key = watchKey(file)
  const mark = {
    ...file,
    seconds: end ? duration : Math.min(duration, seconds),
    duration,
    updated: Date.now() / 1000,
  }
  if (Math.abs((savedVideos[key]?.seconds ?? -1) - mark.seconds) < 0.25 && !end) return
  savedVideos[key] = mark
  store('watching', savedVideos)
  if (staticSite) return
  queued = queued
    .then(async () => {
      const res = await api('watching', {
        method: 'POST',
        keepalive: true,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(mark),
      })
      if (savedVideos[key] === mark) {
        mark.updated = res.value.updated
        store('watching', savedVideos)
      }
    })
    .catch(() => {})
}
export function videoRail(id, openResult, artwork, allowed = () => true) {
  const cards = Object.values(savedVideos)
    .filter(allowed)
    .filter(unfinished)
    .sort((a, b) => b.updated - a.updated)
    .map((file) => ({
      title: file.name,
      art: artwork(file),
      meta: timeLabel(file.seconds) + ' / ' + timeLabel(file.duration),
      ratio: file.seconds / file.duration,
      action: () => openResult(file),
    }))
  rail(id, 'Tiếp tục xem', cards)
}
export function rail(id, title, items) {
  const section = $(id)
  section.hidden = !items.length
  section.observer?.disconnect()
  section.replaceChildren()
  if (!items.length) return
  const track = el('div', 'resume-track')
  const head = el('div', 'resume-title', icon('bookmark-check'), el('h2', '', title))
  const move = (direction) =>
    track.scrollBy({ left: direction * (track.firstChild.getBoundingClientRect().width + parseFloat(getComputedStyle(track).columnGap)), behavior: 'smooth' })
  const left = button('square', () => move(-1), icon('chevron-left'))
  const right = button('square', () => move(1), icon('chevron-right'))
  left.ariaLabel = 'Xem mục trước'
  right.ariaLabel = 'Xem mục sau'
  const arrows = el('div', 'rail-buttons', left, right)
  head.append(arrows)
  for (const item of items) {
    const progress = el('progress')
    progress.max = 1
    progress.value = item.ratio
    progress.ariaLabel = 'Tiến độ'
    const caption = el(
      'span',
      'resume-copy',
      el('strong', '', item.title),
      el('small', '', item.meta),
      progress,
    )
    const node = button('resume-card content-card', item.action, item.art, caption)
    node.title = item.title
    track.append(node)
  }
  section.append(head, track)
  function adjust() {
    arrows.hidden = track.scrollWidth <= track.clientWidth + 1
    left.disabled = track.scrollLeft <= 1
    right.disabled = track.scrollWidth - track.scrollLeft <= track.clientWidth + 1
  }
  track.onscroll = adjust
  section.observer = new ResizeObserver(adjust)
  section.observer.observe(track)
  adjust()
}
