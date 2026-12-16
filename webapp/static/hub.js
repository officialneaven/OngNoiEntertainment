import { $, el, icon, api, staticSite, stored, store, tabList, skeletonLines, skeletonCards } from './ui.js'
import { savedVideos, unfinished, timeLabel, rail } from './recent.js'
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
const NEWS_FEEDS = [
  ['Thời sự', 'https://vnexpress.net/rss/thoi-su.rss'],
  ['Kinh doanh', 'https://vnexpress.net/rss/kinh-doanh.rss'],
  ['Giải trí', 'https://vnexpress.net/rss/giai-tri.rss'],
  ['Thể thao', 'https://vnexpress.net/rss/the-thao.rss'],
  ['Sức khỏe', 'https://vnexpress.net/rss/suc-khoe.rss'],
  ['Đời sống', 'https://vnexpress.net/rss/doi-song.rss'],
]
const WORDS = [
  'welcome', 'family', 'morning', 'garden', 'happy', 'peaceful', 'health', 'friend', 'children', 'weather',
  'kitchen', 'market', 'window', 'village', 'memory', 'kindness', 'music', 'letter', 'season', 'travel',
  'bridge', 'flower', 'coffee', 'doctor', 'sunshine', 'holiday', 'picture', 'promise', 'quiet', 'safety',
]
const SHORTCUTS = [
  ['YouTube', 'https://www.youtube.com', 'circle-play'],
  ['Facebook', 'https://www.facebook.com', 'users'],
  ['Zalo', 'https://chat.zalo.me', 'message-circle'],
  ['VTV Go', 'https://vtvgo.vn', 'tv'],
]

let loaded = false
let newsTimer = 0

const aqiLabel = (value) => (value <= 50 ? 'Tốt' : value <= 100 ? 'Trung bình' : value <= 150 ? 'Kém' : 'Xấu')
const aqiLevel = (value) => (value <= 50 ? 'good' : value <= 100 ? 'moderate' : value <= 150 ? 'bad' : 'poor')
const timeAgo = (seconds) => {
  if (!seconds) return ''
  const diff = Math.max(0, Date.now() / 1000 - seconds)
  if (diff < 3600) return Math.max(1, Math.round(diff / 60)) + ' phút trước'
  if (diff < 86400) return Math.round(diff / 3600) + ' giờ trước'
  return Math.round(diff / 86400) + ' ngày trước'
}
const dayNumber = () => Math.floor((Date.now() - new Date(new Date().getFullYear(), 0, 0)) / 86400000)

function renderShortcuts() {
  $('#hub-shortcuts').replaceChildren(
    ...SHORTCUTS.map(([name, href, iconName]) => {
      const link = el('a', 'hub-shortcut panel', icon(iconName), el('span', '', name))
      link.href = href
      link.target = '_blank'
      link.rel = 'noopener'
      return link
    }),
  )
}

export function hubWatching(openResult) {
  const cards = Object.values(savedVideos)
    .filter(unfinished)
    .sort((a, b) => b.updated - a.updated)
    .slice(0, 4)
    .map((file) => {
      const image = el('img')
      image.alt = ''
      image.loading = 'lazy'
      image.src = file.source === 'youtube' ? 'https://i.ytimg.com/vi/' + file.id + '/mqdefault.jpg' : '/static/hanoi.webp'
      image.onerror = () => {
        image.onerror = null
        image.src = '/static/hanoi.webp'
      }
      return {
        title: file.name,
        art: image,
        meta: timeLabel(file.seconds) + ' / ' + timeLabel(file.duration),
        ratio: file.seconds / file.duration,
        action: () => openResult(file),
      }
    })
  rail('#watching-hub', 'Tiếp tục xem', cards)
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

const categories = ['Mới nhất', ...NEWS_FEEDS.map(([name]) => name)]
const lastCategory = stored('news-tab', '')
let category = categories.includes(lastCategory) ? lastCategory : categories[0]
let articles = []
let loadingNews = false
let newsFailed = false

function newsCard(item) {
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
  const info = [category === categories[0] ? item.category : item.source, timeAgo(item.time)]
  link.append(el('span', 'hub-news-copy', el('strong', '', item.title), el('small', '', info.filter(Boolean).join(' · '))))
  return link
}

function renderNews() {
  const box = $('#hub-news')
  const status = $('#news-status')
  const items = category === categories[0]
    ? [...new Map(articles.map((item) => [item.link, item])).values()].slice(0, 8)
    : articles.filter((item) => item.category === category)
  status.hidden = true
  if (!items.length && loadingNews) {
    box.replaceChildren(skeletonCards(category === categories[0] ? 8 : 4))
    return
  }
  box.replaceChildren(...items.map(newsCard))
  if (newsFailed || !items.length) {
    status.hidden = false
    status.textContent = items.length
      ? 'Chưa thể làm mới. Ông vẫn có thể đọc các tin đã tải.'
      : 'Chưa có tin cho mục này. Ông thử tải lại hoặc chọn mục khác nhé.'
  }
}

async function fetchNews() {
  if (!staticSite) {
    const items = await api('hub/news', { signal: AbortSignal.timeout(12000) }).catch(() => [])
    if (Array.isArray(items) && items.length) return items
  }
  const feeds = await Promise.all(
    NEWS_FEEDS.map(([category, url]) =>
      fetch('https://api.rss2json.com/v1/api.json?rss_url=' + encodeURIComponent(url), { signal: AbortSignal.timeout(10000) })
        .then((r) => r.json())
        .then((data) => (data.items || []).slice(0, 4).map((entry) => ({
          title: entry.title,
          link: entry.link,
          source: 'VnExpress',
          category,
          image: entry.thumbnail || '',
          time: entry.pubDate ? new Date(entry.pubDate.replace(' ', 'T') + '+07:00').getTime() / 1000 : 0,
        })))
        .catch(() => []),
    ),
  )
  return feeds.flat()
}

async function loadNews() {
  if (loadingNews) return
  loadingNews = true
  const refresh = $('#hub-news-refresh')
  refresh.disabled = true
  $('#hub-news').setAttribute('aria-busy', 'true')
  if (!articles.length) renderNews()
  try {
    const items = (await fetchNews()).filter((item) => item.title && /^https?:\/\//.test(item.link))
    newsFailed = !items.length
    if (items.length) articles = items.sort((a, b) => b.time - a.time)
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
  $('#news-tabs').replaceWith(tabList($('#hub-news'), 'Chuyên mục tin tức',
    categories.map((name) => [name, name]), category, (name) => {
      category = name
      store('news-tab', name)
      renderNews()
    }))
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
