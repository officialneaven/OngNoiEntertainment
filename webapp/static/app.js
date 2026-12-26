import { $, all, button, icon, stored, store, api, folder, el, retry, selected, collapse, staticSite, skeletonRows, skeletonLines } from './ui.js'
import { marks, syncMarks, refreshVoices } from './reader.js'
import { savedVideos, syncVideo, remember, startTime, timeLabel, videoRail } from './recent.js'
import { setupSearch } from './search.js'
import { showBooks, resumeBook } from './books.js'
import { initXiangqi, showXiangqi } from './xiangqi.js'
import { initHub, showHub } from './hub.js'
import { initFootball, showFootball } from './football.js'

all('[data-icon]').forEach((node) => node.replaceWith(icon(node.dataset.icon)))
const root = document.documentElement
new ResizeObserver(([entry]) => {
  if (entry.contentRect.height) {
    const height = entry.target.getBoundingClientRect().height
    root.style.setProperty('--header-actual', height / parseFloat(getComputedStyle(root).fontSize) + 'rem')
  }
}).observe($('#header'))
new ResizeObserver(([entry]) => {
  const viewport = window.innerHeight
  const height = entry.target.getBoundingClientRect().height
  if (height && viewport) root.style.setProperty('--audio-player-actual', (height / viewport) * 100 + 'dvh')
}).observe($('#audio-player'))
const narrow = matchMedia('(max-width: ' + getComputedStyle(root).getPropertyValue('--screen-compact') + ')')
function sidebars() {
  for (const head of all('.side-head')) {
    head.disabled = !narrow.matches
    head.setAttribute('aria-expanded', String(head.disabled))
    head.onclick = () =>
      head.setAttribute('aria-expanded', String(head.getAttribute('aria-expanded') !== 'true'))
  }
}
sidebars()
narrow.addEventListener('change', sidebars)

const scales = ['small', 'base', 'big', 'huge']
let size = stored('scale', 1)
function adjust(delta) {
  size = Math.min(scales.length - 1, Math.max(0, size + delta))
  $('#text-size').value = String(size)
  root.dataset.scale = scales[size]
  $('#smaller').disabled = size === 0
  $('#larger').disabled = size === scales.length - 1
  store('scale', size)
}
$('#text-size').onchange = (event) => adjust(Number(event.target.value) - size)
$('#smaller').onclick = () => adjust(-1)
$('#larger').onclick = () => adjust(1)
adjust(0)
const sideToggle = $('#side-toggle')
let sidesCollapsed = stored('sides-collapsed', false)
function applySides() {
  const collapsed = sidesCollapsed && !narrow.matches
  document.body.classList.toggle('sides-collapsed', collapsed)
  sideToggle.title = collapsed ? 'Hiện cột bên' : 'Thu gọn cột bên'
  sideToggle.setAttribute('aria-label', sideToggle.title)
  sideToggle.setAttribute('aria-pressed', String(collapsed))
  sideToggle.replaceChildren(icon(sidesCollapsed ? 'maximize-2' : 'minimize-2'))
}
sideToggle.onclick = () => {
  sidesCollapsed = !sidesCollapsed
  store('sides-collapsed', sidesCollapsed)
  applySides()
}
applySides()
narrow.addEventListener('change', applySides)
let lists = [],
  current,
  track = 0,
  player
const thumbnail = (id, quality = 'mqdefault') => 'https://i.ytimg.com/vi/' + id + '/' + quality + '.jpg'
function art(item, large = false) {
  const img = el('img')
  img.alt = ''
  img.loading = large ? 'eager' : 'lazy'
  img.onerror = () => {
    img.onerror = null
    img.src = '/static/hanoi.webp'
  }
  img.src = large && item.poster ? item.poster : thumbnail(item.id, large ? 'hqdefault' : 'mqdefault')
  return img
}
function updateTitle(i) {
  track = i
  const item = current.items[i]
  store('last-video', { playlist: current.id, id: item.id })
  $('#title').textContent = item.title
  $('#series').replaceChildren(
    icon('music-2'),
    current.name,
    el('span', '', '·  ' + (i + 1) + ' / ' + current.items.length),
  )
  $('#youtube').href = 'https://www.youtube.com/watch?v=' + item.id + '&list=' + current.id
  all('#tracks .track-play').forEach((node, n) => selected(node, n === i))
  updateAudioPlayer()
}
let playing = null
const videoItem = () => ({
  source: 'youtube',
  id: current.items[track].id,
  name: current.items[track].title,
  playlist: current.id,
})
const stage = $('#stage'),
  settings = $('#settings-dialog'),
  modal = $('#backup')
const errorBox = el('p', 'status')
const mediaLoading = $('#media-loading')
let loadingTimer
function showMediaLoading(show) {
  clearTimeout(loadingTimer)
  mediaLoading.hidden = !show
  if (show) loadingTimer = setTimeout(() => (mediaLoading.hidden = true), 20_000)
}
errorBox.id = 'video-error'
errorBox.setAttribute('role', 'status')
errorBox.hidden = true
stage.after(errorBox)
function errorNotice(msg) {
  errorBox.textContent = msg
  errorBox.hidden = false
}
function capture(ended = false) {
  if (!playing || !player?.getDuration) return
  const id = player.getVideoData?.()?.video_id
  if (id && id !== playing.id) return
  remember(playing, player.getCurrentTime(), player.getDuration(), ended)
}
function collect() {
  capture()
  for (const video of all('video')) video.snapshot?.()
}
setInterval(collect, 5000)
window.addEventListener('pagehide', collect)
document.addEventListener('visibilitychange', () => {
  if (document.hidden) collect()
})
function stop() {
  showMediaLoading(false)
  collect()
  playing = null
  const last = player
  player = null
  last?.destroy?.()
  stage.replaceChildren()
  $('#audio-video').replaceChildren()
  mediaLoading.remove()
  $('#audio-player').hidden = true
  errorBox.hidden = true
}
function poster() {
  stop()
  const item = current.items[track]
  const start = button('poster', () => play(track), art(item, true), $('#youtube .yt').cloneNode(true))
  start.setAttribute('aria-label', 'Phát ' + item.title)
  stage.append(start)
}
function playDrive(file, container, backup = false) {
  const video = el('video')
  video.controls = video.autoplay = video.playsInline = true
  video.title = file.name
  const resume = startTime(file)
  video.onloadedmetadata = () => {
    if (resume && resume < video.duration - 1) video.currentTime = resume
  }
  video.snapshot = () => remember(file, video.currentTime, video.duration, video.ended)
  video.onpause = video.snapshot
  video.onended = () => {
    video.snapshot()
    if (backup && track + 1 < current.items.length) play(track + 1)
    else refreshWatching()
  }
  video.src = '/api/drive/file/' + (backup ? current.items[track].backup : file.id) + '/media'
  video.onerror = () => {
    if (!video.isConnected) return
    if (backup) errorNotice('Chưa phát được bản dự phòng. Ông có thể đổi nguồn trong Cài đặt.')
    else {
      const link = el('a', 'outline', 'Mở tệp trên Drive', icon('external-link'))
      link.href = 'https://drive.google.com/file/d/' + file.id + '/view'
      link.target = '_blank'
      link.rel = 'noopener'
      container.replaceChildren(link)
    }
  }
  container.querySelector('video')?.snapshot?.()
  container.replaceChildren(video)
}
function failed(code) {
  showMediaLoading(false)
  const item = current.items[track]
  const blocked = code === 101 || code === 150
  const reason = blocked
    ? 'YouTube không cho phát bài này trong ứng dụng.'
    : code === 100
      ? 'Bài này đã bị gỡ hoặc đặt riêng tư.'
      : code === 153
        ? 'YouTube không xác minh được trang phát.'
        : 'YouTube chưa phát được bài này.'
  if (item.backup && stored('useBackup', true)) {
    const file = videoItem()
    stop()
    playDrive(file, stage, true)
    errorNotice('Đã chuyển sang bản dự phòng vì YouTube không phát được.')
  } else errorNotice(reason + ' Mã ' + code + '. Chọn bài khác hoặc đổi nguồn trong Cài đặt.')
}
function attachPlayer() {
  const node = document.querySelector('#stage iframe, #audio-video iframe')
  if (!node || player || !window.YT?.Player) return
  player = new YT.Player(node, {
    events: {
      onStateChange(e) {
        if (e.target !== player) return
        showMediaLoading(e.data === YT.PlayerState.BUFFERING)
        if (e.data === YT.PlayerState.PLAYING) {
          if ($('#videos').hidden && $('#books').hidden) {
            player.pauseVideo()
            return
          }
          const index = current.items.findIndex((x) => x.id === e.target.getVideoData()?.video_id)
          if (index >= 0) updateTitle(index)
          playing = videoItem()
          errorBox.hidden = true
        }
        if (e.data === YT.PlayerState.PAUSED || e.data === YT.PlayerState.ENDED) {
          capture(e.data === YT.PlayerState.ENDED)
          if (e.data === YT.PlayerState.ENDED) playing = null
          refreshWatching()
        }
        updateAudioPlayer()
      },
      onError(e) {
        if (e.target === player) failed(e.data)
      },
    },
  })
}
window.onYouTubeIframeAPIReady = attachPlayer
function play(i) {
  stop()
  updateTitle((i + current.items.length) % current.items.length)
  const item = videoItem()
  const query = new URLSearchParams({
    listType: 'playlist',
    list: current.id,
    playsinline: 1,
    enablejsapi: 1,
    autoplay: 1,
    origin: location.origin,
  })
  const seconds = Math.floor(startTime(item))
  if (seconds) query.set('start', seconds)
  const node = el('iframe')
  node.title = item.name
  node.allow = 'autoplay; fullscreen; encrypted-media; picture-in-picture'
  node.allowFullscreen = true
  node.src = 'https://www.youtube.com/embed/' + item.id + '?' + query
  const target = $('#books').hidden ? stage : $('#audio-video')
  target.replaceChildren(node)
  if ($('#books').hidden) stage.append(mediaLoading)
  else $('#audio-player').append(mediaLoading)
  showMediaLoading(true)
  $('#audio-player').hidden = target === stage
  updateAudioPlayer()
  if (!$('#yt-api')) {
    const script = el('script')
    script.id = 'yt-api'
    script.src = 'https://www.youtube.com/iframe_api'
    document.head.append(script)
  } else attachPlayer()
  if (stage.getBoundingClientRect().top < 0) stage.scrollIntoView()
}
function movePlayer(target) {
  const frame = document.querySelector('#stage iframe, #audio-video iframe')
  if (frame && target) {
    target.replaceChildren(frame)
    if (target === stage) stage.append(mediaLoading)
    else $('#audio-player').append(mediaLoading)
  }
}
function updateAudioPlayer() {
  const active = !$('#books').hidden && Boolean(player && current)
  $('#audio-player').hidden = !active
  $('#home').classList.toggle('audio-active', active)
  $('#reader').classList.toggle('audio-active', active)
  if (!current) return
  $('#audio-title').textContent = current.items[track]?.title || ''
  $('#audio-series').textContent = current.name + ' · ' + (track + 1) + ' / ' + current.items.length
  const item = current.items[track]
  $('#audio-cover').src = item.poster || thumbnail(item.id)
  const state = player?.getPlayerState?.()
  const paused = [window.YT?.PlayerState?.PAUSED, window.YT?.PlayerState?.ENDED].includes(state)
  $('#audio-toggle').replaceChildren(icon(paused ? 'play' : 'pause'))
  $('#audio-toggle').setAttribute('aria-label', paused ? 'Phát' : 'Tạm dừng')
  fillAudioProgress()
}
function fillAudioProgress() {
  const duration = player?.getDuration?.() || 0
  const seconds = player?.getCurrentTime?.() || 0
  $('#audio-time-current').textContent = timeLabel(seconds)
  $('#audio-time-total').textContent = timeLabel(duration)
  $('#audio-seek').value = duration ? Math.round((seconds / duration) * 1000) : 0
  $('#audio-seek').disabled = !duration
}
setInterval(() => {
  if (!$('#audio-player').hidden) fillAudioProgress()
}, 1000)
function fillAudioList() {
  $('#audio-playlists').replaceChildren(
    ...lists.map((list, index) =>
      button(
        'audio-choice',
        () => {
          choose(index, true)
          fillAudioList()
        },
        icon('list-music'),
        list.name,
      ),
    ),
  )
  $('#audio-tracks').replaceChildren(
    ...current.items.map((item, index) =>
      button(
        index === track ? 'audio-choice active' : 'audio-choice',
        () => {
          play(index)
          fillAudioList()
        },
        icon(index === track ? 'volume-2' : 'circle-play'),
        el('span', 'track-title', item.title),
      ),
    ),
  )
  all('#audio-playlists button').forEach((node, index) => selected(node, lists[index].id === current.id))
  $('#audio-tracks button.active')?.scrollIntoView({ block: 'nearest' })
}
$('#audio-previous').replaceChildren(icon('skip-back'))
$('#audio-next').replaceChildren(icon('skip-forward'))
$('#audio-toggle').onclick = () => {
  if (player?.getPlayerState?.() === window.YT?.PlayerState?.PLAYING) player.pauseVideo()
  else player?.playVideo()
  setTimeout(updateAudioPlayer, 200)
}
$('#audio-previous').onclick = () => play(track - 1)
$('#audio-next').onclick = () => play(track + 1)
$('#audio-list-open').onclick = () => {
  const menu = $('#audio-menu')
  menu.hidden = !menu.hidden
  if (!menu.hidden) {
    fillAudioList()
    $('#audio-tracks button.active')?.scrollIntoView({ block: 'nearest' })
  }
}
$('#audio-seek').oninput = (event) => {
  const duration = player?.getDuration?.() || 0
  $('#audio-time-current').textContent = timeLabel((Number(event.target.value) / 1000) * duration)
}
$('#audio-seek').onchange = (event) => {
  const duration = player?.getDuration?.() || 0
  if (duration) player.seekTo((Number(event.target.value) / 1000) * duration, true)
}
document.addEventListener('pointerdown', (event) => {
  if (!event.target.closest('#audio-player')) $('#audio-menu').hidden = true
})
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') $('#audio-menu').hidden = true
})
async function removeTrack(i) {
  const item = current?.items[i]
  if (!item) return
  const sure = confirm(
    'Xoá "' + item.title + '" khỏi danh sách phát "' + current.name + '"?\nVideo vẫn còn trên YouTube, chỉ bỏ khỏi danh sách này.',
  )
  if (!sure) return
  try {
    await api('playlists/' + encodeURIComponent(current.id) + '/items/' + encodeURIComponent(item.id), { method: 'DELETE' })
    await reloadLists()
  } catch (e) {
    errorNotice(e.message)
  }
}
function choose(index, auto = false, position = 0) {
  stop()
  current = lists[index]
  $('#track-count').textContent = current.items.length
  all('#playlists button').forEach((node, n) => {
    selected(node, n === index)
    node.lastChild.toggleAttribute('hidden', n !== index)
  })
  $('#tracks').replaceChildren(
    ...current.items.map((item, i) => {
      const row = el('div', 'track-row')
      row.append(button('track-play', () => play(i), art(item), el('span', 'track-title', item.title), icon('circle-play')))
      if (!staticSite) {
        const remove = button('square track-remove', () => removeTrack(i), icon('trash-2'))
        remove.setAttribute('aria-label', 'Xoá ' + item.title + ' khỏi danh sách phát')
        remove.title = 'Xoá khỏi danh sách phát'
        row.append(remove)
      }
      return row
    }),
  )
  updateTitle(position)
  collapse()
  if (auto) play(position)
  else poster()
}
function openResult(file) {
  if (file.source === 'book') {
    switchTab('books')
    resumeBook(file)
    return
  }
  switchTab('video')
  const index = lists.findIndex((p) => p.id === file.playlist)
  if (file.source === 'drive') {
    if (index >= 0) choose(index)
    poster()
    modal.showModal()
    $('#folder-link').hidden = true
    $('#drive-list').textContent = file.name
    playDrive(file, $('#drive-media'))
  } else if (index >= 0) {
    const position = lists[index].items.findIndex((v) => v.id === file.id)
    if (position >= 0) choose(index, true, position)
  }
}
function refreshWatching(id = '#watching') {
  const allowed = (file) => !file.playlist || lists.some((list) => list.id === file.playlist)
  videoRail(id, openResult, (file) =>
    file.source === 'youtube' ? art(file) : el('span', 'mini-book', icon('monitor-play')), allowed)
}
function renderPlaylists() {
  $('#count').textContent = lists.length
  $('#playlists').replaceChildren(
    ...lists.map((list, i) => {
      const cover = el('span', 'cover')
      const tile = list.cover ?? 0
      cover.style.setProperty('--x', (tile % 3) * 50 + '%')
      cover.style.setProperty('--y', Math.floor(tile / 3) * 50 + '%')
      return button(
        '',
        () => choose(i, true),
        cover,
        el('span', 'label', list.name, el('small', '', list.items.length + ' video')),
        icon('audio-lines'),
      )
    }),
  )
}
async function reloadLists() {
  lists = await api('playlists')
  renderPlaylists()
  if (!lists.length) return
  const id = current?.id
  const index = Math.max(0, lists.findIndex((list) => list.id === id))
  choose(index, false, Math.min(track, Math.max(0, lists[index].items.length - 1)))
}
let eventsSource = null
function subscribeEvents() {
  if (staticSite || eventsSource || !window.EventSource) return
  eventsSource = new EventSource('/api/events')
  eventsSource.addEventListener('playlists', () => {
    reloadLists().catch(() => {})
  })
}
async function loadVideo() {
  $('#playlists').replaceChildren(skeletonRows(8))
  try {
    lists = await api('playlists')
    renderPlaylists()
    $('#video-main').hidden = false
    const lastVideo = stored('last-video', null)
    const index = Math.max(0, lists.findIndex((list) => list.id === lastVideo?.playlist))
    choose(index, false, Math.max(0, lists[index].items.findIndex((item) => item.id === lastVideo?.id)))
    await Promise.all([syncVideo(), syncMarks()])
    refreshWatching()
    if (!$('#hub').hidden) refreshWatching('#watching-hub')
    subscribeEvents()
  } catch (e) {
    retry($('#playlists'), e, loadVideo)
  }
}
$('#next').onclick = () => play(track + 1)
$('#previous').onclick = () => play(track - 1)
let driveRequest = 0
async function showBackup(path) {
  const ticket = ++driveRequest
  const list = $('#drive-list')
  const id = path.at(-1)
  $('#folder-link').hidden = false
  $('#folder-link').href = 'https://drive.google.com/drive/folders/' + id
  $('#drive-media video')?.snapshot?.()
  $('#drive-media').replaceChildren()
  list.replaceChildren(skeletonRows(4))
  try {
    const files = await folder(id)
    if (ticket !== driveRequest) return
    list.replaceChildren()
    if (path.length > 1)
      list.append(button('', () => showBackup(path.slice(0, -1)), icon('arrow-left'), 'Trở lại'))
    for (const f of files) {
      if (f.isFolder) list.append(button('', () => showBackup([...path, f.id]), icon('folder'), f.name))
      else if (/^(video|audio)\//.test(f.mimeType)) {
        list.append(
          button(
            '',
            () => {
              playDrive({ source: 'drive', name: f.name, id: f.id, playlist: current.id }, $('#drive-media'))
              all('#drive-list button').forEach((b) => selected(b, b.textContent === f.name))
              modal.scrollTop = 0
            },
            icon('circle-play'),
            f.name,
          ),
        )
      }
    }
    if (!files.length) list.append('Thư mục trống.')
  } catch (e) {
    if (ticket === driveRequest) retry(list, e, () => showBackup(path))
  }
}
let watchdogTicket = 0
async function runWatchdog() {
  const ticket = ++watchdogTicket
  const appDot = $('#wd-app')
  if (appDot) appDot.className = 'watchdog-dot green'
  const ttsDot = $('#wd-tts')
  if (ttsDot) {
    ttsDot.className = 'watchdog-dot'
    try {
      // Bỏ qua cache 10 phút để phát hiện dịch vụ giọng đọc vừa tắt/bật.
      const r = await fetch('/api/tts/voices?probe=1', {
        cache: 'no-store',
        signal: AbortSignal.timeout(12000),
      })
      const data = r.ok ? await r.json() : null
      if (ticket === watchdogTicket && ttsDot) {
        const ready = Array.isArray(data?.voices) && data.voices.length > 0
        ttsDot.className = ready ? 'watchdog-dot green' : 'watchdog-dot red'
      }
    } catch {
      if (ticket === watchdogTicket && ttsDot) ttsDot.className = 'watchdog-dot red'
    }
  }
  const googleDot = $('#wd-google')
  if (googleDot && !staticSite) {
    googleDot.className = 'watchdog-dot'
    googleDot.title = ''
    try {
      const r = await fetch('/api/google/status', {
        cache: 'no-store',
        signal: AbortSignal.timeout(12000),
      })
      const data = r.ok ? await r.json() : null
      if (ticket === watchdogTicket && googleDot) {
        googleDot.className = data?.ok ? 'watchdog-dot green' : 'watchdog-dot red'
        if (data?.ok) {
          if (data.canWrite === false) googleDot.title = 'Chưa có quyền ghi Drive. Cần cấp lại quyền Google.'
        } else googleDot.title = data?.error || 'Không kết nối được Google.'
      }
    } catch {
      if (ticket === watchdogTicket && googleDot) googleDot.className = 'watchdog-dot red'
    }
  }
  const engDot = $('#wd-engine')
  if (engDot) {
    engDot.className = 'watchdog-dot'
    try {
      const r = await fetch('/api/xiangqi/move', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ fen: 'rnbakabnr/9/1c5c1/p1p1p1p1p/9/9/P1P1P1P1P/1C5C1/9/RNBAKABNR w - - 0 1', movetime: 100 }),
        signal: AbortSignal.timeout(20000),
      })
      if (ticket === watchdogTicket && engDot) engDot.className = r.ok ? 'watchdog-dot green' : 'watchdog-dot red'
    } catch {
      if (ticket === watchdogTicket && engDot) engDot.className = 'watchdog-dot red'
    }
  }
}
$('#settings-open').onclick = () => {
  $('#play-options').hidden = !current || $('#videos').hidden
  $('#settings-name').textContent = current?.items[track]?.title || ''
  $('#use-backup').checked = stored('useBackup', true)
  settings.showModal()
  if (!staticSite) {
    refreshBookCache()
    refreshVoices()
  }
  runWatchdog()
}
$('#watchdog-check').onclick = () => runWatchdog()
$('#reader-settings').onclick = () => $('#settings-open').click()
async function refreshBookCache() {
  const list = $('#book-cache-list')
  list.replaceChildren(skeletonLines(3))
  try {
    const items = await api('cache')
    if (!items.length) {
      list.textContent = 'Chưa có sách nào được lưu cache.'
      return
    }
    list.replaceChildren(
      ...items.map((item) => {
        const details = [item.pages ? item.pages + ' trang' : '', item.hasContents ? 'mục lục' : '']
          .filter(Boolean)
          .join(' · ')
        const remove = button('outline', async () => {
          remove.disabled = true
          remove.textContent = 'Đang xóa…'
          try {
            await api('cache/' + encodeURIComponent(item.id), { method: 'DELETE' })
            refreshBookCache()
          } catch (error) {
            remove.disabled = false
            remove.textContent = 'Xóa cache'
            remove.title = error.message
          }
        }, 'Xóa cache')
        return el(
          'div',
          'cache-item',
          el('span', 'cache-item-copy', el('strong', '', item.name), el('small', '', details || 'tệp đã tải')),
          remove,
        )
      }),
    )
  } catch (error) {
    retry(list, error, refreshBookCache)
  }
}
$('#use-backup').onchange = (e) => store('useBackup', e.target.checked)
$('#settings-close').onclick = () => settings.close()
$('#youtube').onclick = () => {
  settings.close()
  poster()
}
$('#drive').onclick = () => {
  settings.close()
  poster()
  modal.showModal()
  showBackup([current.folderId])
}
$('#close').onclick = () => modal.close()
modal.onclose = () => {
  driveRequest++
  $('#drive-media video')?.snapshot?.()
  $('#drive-media').replaceChildren()
  refreshWatching()
}
function switchTab(view) {
  store('active-tab', view)
  const tabs = {
    hub: $('#hub-tab'),
    video: $('#video-tab'),
    books: $('#book-tab'),
    xiangqi: $('#xiangqi-tab'),
    football: $('#football-tab'),
  }
  for (const [name, node] of Object.entries(tabs)) node.setAttribute('aria-pressed', String(view === name))
  $('#hub').hidden = view !== 'hub'
  $('#videos').hidden = view !== 'video'
  $('#books').hidden = view !== 'books'
  $('#xiangqi').hidden = view !== 'xiangqi'
  $('#football').hidden = view !== 'football'
  if (view !== 'books') {
    $('#audio-player').hidden = true
    $('#audio-menu').hidden = true
    $('#home').classList.remove('audio-active')
    $('#reader').classList.remove('audio-active')
    if (view !== 'video') {
      player?.pauseVideo?.()
      $('#stage video')?.pause()
    }
  }
  if (view === 'hub') {
    showHub()
    refreshWatching('#watching-hub')
  } else if (view === 'football') {
    showFootball()
  } else if (view === 'xiangqi') {
    showXiangqi()
  } else if (view === 'books') {
    if (player && current) movePlayer($('#audio-video'))
    else if (current) poster()
    showBooks()
    updateAudioPlayer()
  } else {
    movePlayer(stage)
    refreshWatching()
    syncVideo().then(() => refreshWatching())
  }
  collapse()
}
$('#hub-tab').onclick = () => switchTab('hub')
$('#book-tab').onclick = () => switchTab('books')
$('#video-tab').onclick = () => switchTab('video')
$('#xiangqi-tab').onclick = () => switchTab('xiangqi')
$('#football-tab').onclick = () => switchTab('football')
$('#hub-football-open').onclick = () => switchTab('football')
initHub()
initFootball()
initXiangqi()
window.addEventListener('sync-data', ({ detail }) => {
  if (detail.includes('watching')) {
    Object.assign(savedVideos, stored('watching', {}))
    refreshWatching()
    if (!$('#hub').hidden) refreshWatching('#watching-hub')
  }
})

function restoreReader() {
  if (location.hash !== '#doc-sach') return
  const latest = Object.entries(marks)
    .filter(([k, m]) => k.startsWith('book_') && m?.name)
    .sort((a, b) => b[1].updated - a[1].updated)
  const last = latest.find(([key]) => key === 'book_' + history.state?.fileId) || latest[0]
  if (last) resumeBook({ id: last[0].slice(5), name: last[1].name }, true)
}
async function hostedSearch(term) {
  const plain = (s) => s.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '').replaceAll('đ', 'd')
  const words = plain(term).split(/\s+/)
  const videos = lists.flatMap((list) => list.items
    .filter((item) => words.every((word) => plain(item.title + ' ' + list.name).includes(word)))
    .map((item) => ({ source: 'youtube', id: item.id, name: item.title, playlist: list.id })))
  const data = await api('drive/search?q=' + encodeURIComponent(term))
  return { ...data, files: [...videos, ...data.files] }
}
if (staticSite) {
  $('#drive').hidden = $('#use-backup').closest('label').hidden = $('#book-cache').hidden = true
  const googleRow = $('#wd-google')?.closest('.watchdog-row')
  if (googleRow) googleRow.hidden = true
}
setupSearch(openResult, staticSite ? hostedSearch : undefined)
const requested = location.hash === '#doc-sach' ? 'books' : stored('active-tab', 'hub')
const tab = ['hub', 'video', 'books', 'xiangqi', 'football'].includes(requested) ? requested : 'hub'
switchTab(tab)
loadVideo().then(() => {
  if (!$('#books').hidden) restoreReader()
})
