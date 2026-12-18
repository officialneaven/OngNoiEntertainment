import { $, el, icon, button, staticSite, stored, store, tabList, skeletonLines, skeletonCards } from './ui.js'
import { manutd } from './football.js'

const NHATRANG = { lat: 12.2388, lon: 109.1967 }
const WEATHER_TEXT = {
  0: 'Trời quang', 1: 'Gần quang', 2: 'Mây rải rác', 3: 'Nhiều mây', 45: 'Sương mù', 48: 'Sương mù dày',
  51: 'Mưa phùn nhẹ', 53: 'Mưa phùn', 55: 'Mưa phùn dày', 56: 'Mưa phùn lạnh', 57: 'Mưa phùn lạnh',
  61: 'Mưa nhẹ', 63: 'Mưa vừa', 65: 'Mưa to', 66: 'Mưa lạnh', 67: 'Mưa lạnh',
  71: 'Tuyết nhẹ', 73: 'Tuyết vừa', 75: 'Tuyết dày', 77: 'Tuyết hạt',
  80: 'Mưa rào nhẹ', 81: 'Mưa rào vừa', 82: 'Mưa rào rất to', 85: 'Mưa tuyết', 86: 'Mưa tuyết',
  95: 'Dông', 96: 'Dông kèm mưa đá', 99: 'Dông kèm mưa đá',
}
function weatherIcon(code) {
  if (code === 0) return 'weather-clear'
  if (code === 1 || code === 2) return 'weather-partly'
  if (code === 3) return 'weather-cloud'
  if (code === 45 || code === 48) return 'weather-fog'
  if ([51, 53, 55, 56, 57].includes(code)) return 'weather-drizzle'
  if ([61, 63, 66, 67, 80, 81].includes(code)) return 'weather-rain'
  if ([65, 82].includes(code)) return 'weather-heavy'
  if ([71, 73, 75, 77, 85, 86].includes(code)) return 'weather-snow'
  if ([95, 96, 99].includes(code)) return 'weather-storm'
  return 'weather-cloud'
}
const WORDS = [
  'welcome', 'family', 'morning', 'garden', 'happy', 'peaceful', 'health', 'friend', 'children', 'weather',
  'kitchen', 'market', 'window', 'village', 'memory', 'kindness', 'music', 'letter', 'season', 'travel',
  'bridge', 'flower', 'coffee', 'doctor', 'sunshine', 'holiday', 'picture', 'promise', 'quiet', 'safety',
]
const DEFAULT_SHORTCUTS = [
  { name: 'YouTube', href: 'https://www.youtube.com', icon: 'circle-play' },
  { name: 'Facebook', href: 'https://www.facebook.com', icon: 'users' },
  { name: 'Zalo', href: 'https://chat.zalo.me', icon: 'message-circle' },
  { name: 'Daophim', href: 'https://daophim.me', icon: 'monitor-play' },
  { name: 'VTV Go', href: 'https://vtvgo.vn', icon: 'tv' },
]
const SHORTCUT_ICONS = [
  ['globe', 'Trang web'],
  ['circle-play', 'Video'],
  ['monitor-play', 'Phim'],
  ['tv', 'Truyền hình'],
  ['users', 'Mạng xã hội'],
  ['message-circle', 'Trò chuyện'],
  ['newspaper', 'Tin tức'],
  ['book-open', 'Sách'],
  ['music-2', 'Nhạc'],
  ['trophy', 'Thể thao'],
  ['mail', 'Thư'],
  ['library', 'Thư viện'],
  ['link-2', 'Liên kết'],
]
const SHORTCUT_KEY = 'hub-shortcuts'

function loadShortcuts() {
  const saved = stored(SHORTCUT_KEY, null)
  if (!Array.isArray(saved)) return DEFAULT_SHORTCUTS.map((item) => ({ ...item }))
  return saved
    .filter((item) => item && typeof item.name === 'string' && typeof item.href === 'string')
    .map((item) => ({
      name: item.name.trim(),
      href: item.href,
      icon: SHORTCUT_ICONS.some(([name]) => name === item.icon) ? item.icon : 'globe',
    }))
    .filter((item) => item.name && /^https?:\/\//.test(item.href))
}
let shortcuts = loadShortcuts()
let editingShortcut = -1
let shortcutDialog = null

let loaded = false
let newsTimer = 0

const aqiLabel = (value) => (value <= 50 ? 'Tốt' : value <= 100 ? 'Trung bình' : value <= 150 ? 'Kém' : 'Xấu')
const aqiLevel = (value) => (value <= 50 ? 'good' : value <= 100 ? 'moderate' : value <= 150 ? 'bad' : 'poor')
const dayNumber = () => Math.floor((Date.now() - new Date(new Date().getFullYear(), 0, 0)) / 86400000)

function renderShortcuts() {
  const box = $('#hub-shortcuts')
  const tiles = shortcuts.map((item, index) => {
    const link = el('a', 'hub-shortcut panel', icon(item.icon), el('span', '', item.name))
    link.href = item.href
    link.target = '_blank'
    link.rel = 'noopener'
    const edit = button('square hub-shortcut-edit', () => openShortcutDialog(index), icon('pencil'))
    edit.setAttribute('aria-label', 'Sửa lối tắt ' + item.name)
    edit.title = 'Sửa lối tắt'
    return el('div', 'hub-shortcut-item', link, edit)
  })
  const add = button('hub-shortcut panel hub-shortcut-add', () => openShortcutDialog(-1), icon('plus'), el('span', '', 'Thêm'))
  add.setAttribute('aria-label', 'Thêm lối tắt')
  add.title = 'Thêm lối tắt'
  box.replaceChildren(...tiles, add)
}

function normalizeShortcutUrl(raw) {
  let value = String(raw || '').trim()
  if (!value) return ''
  if (!/^[a-z][a-z\d+.-]*:/i.test(value)) value = 'https://' + value
  try {
    const url = new URL(value)
    return ['http:', 'https:'].includes(url.protocol) ? url.href : ''
  } catch {
    return ''
  }
}

function openShortcutDialog(index) {
  if (!shortcutDialog) return
  editingShortcut = index
  const item = index >= 0 ? shortcuts[index] : null
  $('#shortcut-title').textContent = item ? 'Sửa lối tắt' : 'Thêm lối tắt'
  $('#shortcut-name').value = item?.name || ''
  $('#shortcut-url').value = item?.href || ''
  $('#shortcut-icon').value = item?.icon || 'globe'
  $('#shortcut-delete').hidden = !item
  const error = $('#shortcut-error')
  error.hidden = true
  error.textContent = ''
  shortcutDialog.showModal()
  $('#shortcut-name').focus()
}

function closeShortcutDialog() {
  shortcutDialog?.close()
}

function saveShortcut(event) {
  event.preventDefault()
  const name = $('#shortcut-name').value.trim()
  const href = normalizeShortcutUrl($('#shortcut-url').value)
  const iconName = $('#shortcut-icon').value
  const error = $('#shortcut-error')
  if (!name) {
    error.textContent = 'Ông nhập tên lối tắt nhé.'
    error.hidden = false
    return
  }
  if (!href) {
    error.textContent = 'Địa chỉ web phải bắt đầu bằng http:// hoặc https://.'
    error.hidden = false
    return
  }
  const item = { name, href, icon: SHORTCUT_ICONS.some(([key]) => key === iconName) ? iconName : 'globe' }
  if (editingShortcut >= 0) shortcuts[editingShortcut] = item
  else shortcuts.push(item)
  store(SHORTCUT_KEY, shortcuts)
  renderShortcuts()
  closeShortcutDialog()
}

function deleteShortcut() {
  if (editingShortcut < 0) return
  const item = shortcuts[editingShortcut]
  if (!confirm('Xóa lối tắt "' + item.name + '"?')) return
  shortcuts.splice(editingShortcut, 1)
  store(SHORTCUT_KEY, shortcuts)
  renderShortcuts()
  closeShortcutDialog()
}

async function loadWeather() {
  const box = $('#hub-weather')
  box.replaceChildren(el('div', 'skeleton-stack', el('span', 'skeleton skeleton-block'), el('span', 'skeleton skeleton-line short')))
  try {
    const [forecast, air] = await Promise.all([
      fetch(
        'https://api.open-meteo.com/v1/forecast?latitude=' + NHATRANG.lat + '&longitude=' + NHATRANG.lon +
          '&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m' +
          '&daily=temperature_2m_max,temperature_2m_min,weather_code,precipitation_probability_max' +
          '&timezone=Asia%2FBangkok&forecast_days=3',
      ).then((r) => r.json()),
      fetch(
        'https://air-quality-api.open-meteo.com/v1/air-quality?latitude=' + NHATRANG.lat + '&longitude=' + NHATRANG.lon + '&current=us_aqi',
      )
        .then((r) => r.json())
        .catch(() => null),
    ])
    const current = forecast.current || {}
    const days = (forecast.daily?.time || []).map((date, index) => ({
      date,
      min: Math.round(forecast.daily.temperature_2m_min[index]),
      max: Math.round(forecast.daily.temperature_2m_max[index]),
      code: forecast.daily.weather_code[index],
      rain: Math.round(forecast.daily.precipitation_probability_max?.[index] ?? 0),
    }))
    const aqi = air?.current?.us_aqi
    const metric = (iconName, label, value) =>
      el('span', 'hub-weather-metric', icon(iconName), el('small', '', label), el('strong', '', value))
    const metrics = el(
      'div',
      'hub-weather-metrics',
      metric('thermometer', 'Cảm giác', Math.round(current.apparent_temperature ?? current.temperature_2m) + '°'),
      metric('droplets', 'Độ ẩm', Math.round(current.relative_humidity_2m ?? 0) + '%'),
      metric('wind', 'Gió', Math.round(current.wind_speed_10m ?? 0) + ' km/h'),
      metric('umbrella', 'Mưa', (days[0]?.rain ?? 0) + '%'),
    )
    if (typeof aqi === 'number') {
      const airBox = metric('leaf', 'Không khí', aqiLabel(aqi) + ' · AQI ' + Math.round(aqi))
      airBox.classList.add('hub-aqi')
      airBox.dataset.aqi = aqiLevel(aqi)
      airBox.title = 'Chất lượng không khí: ' + aqiLabel(aqi)
      metrics.append(airBox)
    }
    box.replaceChildren(
      el(
        'div',
        'hub-weather-now',
        icon(weatherIcon(current.weather_code)),
        el('strong', 'hub-temp', Math.round(current.temperature_2m) + '°'),
        el('span', 'hub-weather-copy', el('b', '', WEATHER_TEXT[current.weather_code] || 'Hôm nay')),
      ),
      metrics,
    )
    const row = el('div', 'hub-forecast')
    for (const day of days) {
      const date = new Date(day.date + 'T12:00:00')
      row.append(
        el(
          'div',
          'hub-forecast-day',
          el('small', '', date.toLocaleDateString('vi-VN', { weekday: 'short' })),
          icon(weatherIcon(day.code)),
          el('b', '', day.max + '°'),
          el('small', '', day.min + '°'),
        ),
      )
    }
    box.append(row)
  } catch {
    box.textContent = 'Chưa tải được thời tiết.'
  }
}

async function loadMarket() {
  const box = $('#hub-market')
  box.replaceChildren(skeletonLines(2))
  try {
    const data = await fetch('https://open.er-api.com/v6/latest/USD').then((r) => r.json())
    const vnd = data?.rates?.VND
    if (!vnd) throw Error('missing')
    box.replaceChildren(
      el('p', 'hub-market-rate', el('strong', '', '1 USD = ' + Math.round(vnd).toLocaleString('vi-VN') + ' VND')),
      el('small', '', 'Cập nhật ' + new Date(data.time_last_update_unix * 1000).toLocaleDateString('vi-VN')),
    )
  } catch {
    box.textContent = 'Chưa tải được tỷ giá.'
  }
}

async function loadWord() {
  const box = $('#hub-word')
  box.replaceChildren(skeletonLines(2))
  try {
    const word = WORDS[dayNumber() % WORDS.length]
    const data = await fetch('https://api.dictionaryapi.dev/api/v2/entries/en/' + word).then((r) => r.json())
    const entry = Array.isArray(data) ? data[0] : null
    if (!entry) throw Error('empty')
    const phonetic = entry.phonetic || entry.phonetics?.find((item) => item.text)?.text || ''
    const meaning = entry.meanings?.[0]
    const definition = meaning?.definitions?.[0]
    box.replaceChildren(
      el('p', 'hub-word-word', el('strong', '', entry.word), phonetic ? el('span', '', ' /' + phonetic.replaceAll('/', '') + '/') : ''),
      el('p', '', definition?.definition || ''),
      definition?.example ? el('small', 'hub-word-example', '“' + definition.example + '”') : '',
    )
  } catch {
    box.closest('.hub-card').hidden = true
  }
}

async function loadFootball() {
  const box = $('#hub-football')
  box.replaceChildren(skeletonLines(2))
  try {
    const data = await manutd()
    const last = data.results[0]
    const next = data.fixtures[0]
    const line = (match, label) => {
      if (!match) return el('p', 'hub-football-empty', label + ': chưa có lịch.')
      const score = match.state === 'post' ? ' ' + match.home.score + ' – ' + match.away.score : ''
      const date = new Date(match.date).toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit' })
      const prefix = match.home.id === '360' ? 'vs' : 'tại'
      const rival = match.home.id === '360' ? match.away.name : match.home.name
      return el('p', 'hub-football-line', el('small', '', label), el('small', '', date), el('span', '', prefix + ' ' + rival + score))
    }
    box.replaceChildren(line(last, 'Gần nhất'), line(next, 'Sắp tới'))
  } catch {
    box.textContent = 'Chưa tải được dữ liệu bóng đá.'
  }
}

const categories = ['Mới nhất', 'Thời sự', 'Quốc phòng', 'Kinh doanh', 'Giải trí', 'Thể thao', 'Sức khỏe', 'Đời sống']
const pageSize = 24
let visible = pageSize
const newsDay = (seconds) => Math.floor((seconds + 7 * 3600) / 86400)
const newsClock = new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', hour: '2-digit', minute: '2-digit' })
const source = $('#news-source')
const day = $('#news-day')
const lastCategory = stored('news-tab', '')
let category = categories.includes(lastCategory) ? lastCategory : categories[0]
let articles = []
let loadingNews = false
let newsFailed = false

function newsCard(item, today) {
  const cover = el('span', 'news-cover', icon('newspaper'))
  const link = el('a', 'hub-news-item content-card', cover)
  link.title = item.title
  link.href = item.link
  link.target = '_blank'
  link.rel = 'noopener'
  if (typeof item.image === 'string' && item.image.startsWith('https://')) {
    const image = el('img')
    image.alt = ''
    image.loading = 'lazy'
    image.onerror = () => image.remove()
    image.src = item.image
    cover.append(image)
  }
  const stamp = newsClock.format(item.time * 1000)
  const when = newsDay(item.time) === today ? stamp : 'Hôm qua ' + stamp
  const paper = item.source === 'Quân đội nhân dân' ? 'QĐND' : item.source
  link.append(el('span', 'hub-news-copy', el('strong', '', item.title), el('small', '', paper + ' · ' + when)))
  return link
}

function resetNews() {
  visible = pageSize
  renderNews()
}

function renderNews() {
  const box = $('#hub-news')
  const status = $('#news-status')
  const more = $('#news-more')
  const today = newsDay(Date.now() / 1000)
  const items = articles.filter((item) => {
    const age = today - newsDay(item.time)
    return age >= 0 && age <= 1 && (!day.value || age === Number(day.value)) &&
      (!source.value || source.value === item.source) &&
      (category === categories[0] || item.category === category)
  })
  status.hidden = true
  more.hidden = items.length <= visible
  more.textContent = 'Xem thêm tin (' + Math.max(0, items.length - visible) + ')'
  if (!items.length && loadingNews) {
    box.replaceChildren(skeletonCards(8))
    return
  }
  box.replaceChildren(...items.slice(0, visible).map((item) => newsCard(item, today)))
  if (newsFailed || !items.length) {
    status.hidden = false
    status.textContent = newsFailed
      ? (items.length ? 'Chưa thể làm mới. Ông vẫn có thể đọc các tin đã tải.' : 'Chưa tải được tin. Ông thử tải lại nhé.')
      : 'Chưa có tin cho mục này. Ông thử chọn ngày hoặc chuyên mục khác nhé.'
  }
}

async function loadNews() {
  if (loadingNews) return
  loadingNews = true
  const refresh = $('#hub-news-refresh')
  refresh.disabled = true
  $('#hub-news').setAttribute('aria-busy', 'true')
  if (!articles.length) renderNews()
  try {
    const response = await fetch(staticSite ? '/api/news' : '/api/hub/news', { signal: AbortSignal.timeout(12000) })
    if (!response.ok) throw Error('Không tải được tin')
    const items = (await response.json()).filter((item) => item.title && /^https?:\/\//.test(item.link))
    newsFailed = !items.length
    if (items.length) articles = items
  } catch {
    newsFailed = true
  } finally {
    loadingNews = false
    refresh.disabled = false
    $('#hub-news').setAttribute('aria-busy', 'false')
    renderNews()
  }
}

export function showHub() {
  if (loaded) return
  loaded = true
  $('#hub-date').textContent = new Date().toLocaleDateString('vi-VN', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
  renderShortcuts()
  loadWeather()
  loadMarket()
  loadWord()
  loadNews()
  loadFootball()
}

export function initHub() {
  const tabs = tabList($('#hub-news'), 'Chuyên mục tin tức',
    categories.map((name) => [name, name]), category, (name) => {
      category = name
      store('news-tab', name)
      if (!compatible()) source.value = ''
      resetNews()
    })
  $('#news-tabs').replaceWith(tabs)
  function compatible() {
    return !source.value || category === categories[0] ||
      (category === 'Quốc phòng') === (source.value === 'Quân đội nhân dân')
  }
  source.onchange = () => {
    if (!compatible()) tabs.firstChild.click()
    else resetNews()
  }
  day.onchange = resetNews
  $('#news-more').onclick = () => {
    const firstNew = visible
    visible += pageSize
    renderNews()
    $('#hub-news').children[firstNew]?.focus({ preventScroll: true })
  }
  shortcutDialog = $('#shortcut-dialog')
  $('#shortcut-icon').replaceChildren(
    ...SHORTCUT_ICONS.map(([value, label]) => {
      const option = el('option', '', label)
      option.value = value
      return option
    }),
  )
  $('#shortcut-form').onsubmit = saveShortcut
  $('#shortcut-close').onclick = closeShortcutDialog
  $('#shortcut-delete').onclick = deleteShortcut
  shortcutDialog?.addEventListener('pointerdown', (event) => {
    if (event.target === shortcutDialog) closeShortcutDialog()
  })
  $('#hub-news-refresh').onclick = () => loadNews()
  $('#hub-weather-refresh').onclick = () => loadWeather()
  // Refresh news, weather and football every 10 minutes while the hub is open.
  clearInterval(newsTimer)
  newsTimer = setInterval(() => {
    if (!$('#hub').hidden) {
      loadWeather()
      loadFootball()
      loadNews()
    }
  }, 600000)
}
