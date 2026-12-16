import { $, el, button, icon, api, staticSite } from './ui.js'
import { savedVideos, unfinished, timeLabel, rail } from './recent.js'
import { manutd } from './football.js'

const NHATRANG = { lat: 12.2388, lon: 109.1967 }
const WEATHER_TEXT = {
  0: 'Trời quang', 1: 'Gần quang', 2: 'Mây rải rác', 3: 'Nhiều mây', 45: 'Sương mù', 48: 'Sương mù',
  51: 'Mưa phùn nhẹ', 53: 'Mưa phùn', 55: 'Mưa phùn dày', 61: 'Mưa nhẹ', 63: 'Mưa vừa', 65: 'Mưa to',
  80: 'Mưa rào nhẹ', 81: 'Mưa rào vừa', 82: 'Mưa rào rất to', 95: 'Dông', 96: 'Dông kèm mưa đá', 99: 'Dông kèm mưa đá',
}
const NEWS_FEEDS = [
  ['VnExpress', 'https://vnexpress.net/rss/tin-moi-nhat.rss'],
  ['Thanh Niên', 'https://thanhnien.vn/rss/home.rss'],
  ['Dân Trí', 'https://dantri.com.vn/rss/home.rss'],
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
  ['Gmail', 'https://mail.google.com', 'mail'],
  ['GitHub', 'https://github.com/officialneaven', 'globe'],
  ['VTV Go', 'https://vtvgo.vn', 'tv'],
  ['Wikipedia', 'https://vi.wikipedia.org', 'globe'],
  ['Google', 'https://www.google.com', 'search'],
]

let loaded = false
let newsTimer = 0

const aqiLabel = (value) => (value <= 50 ? 'Tốt' : value <= 100 ? 'Trung bình' : value <= 150 ? 'Kém cho nhóm nhạy cảm' : 'Không tốt')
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
    .slice(0, 6)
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
  try {
    const [forecast, air] = await Promise.all([
      fetch(
        'https://api.open-meteo.com/v1/forecast?latitude=' + NHATRANG.lat + '&longitude=' + NHATRANG.lon +
          '&current=temperature_2m,weather_code&daily=temperature_2m_max,temperature_2m_min,weather_code&timezone=Asia%2FBangkok&forecast_days=3',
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
    }))
    const aqi = air?.current?.us_aqi
    const badge = $('#hub-aqi')
    if (typeof aqi === 'number') {
      badge.textContent = 'AQI ' + Math.round(aqi) + ' · ' + aqiLabel(aqi)
      badge.hidden = false
    } else badge.hidden = true
    box.replaceChildren(
      el(
        'div',
        'hub-weather-now',
        el('strong', 'hub-temp', Math.round(current.temperature_2m) + '°'),
        el('span', 'hub-weather-copy', el('b', '', WEATHER_TEXT[current.weather_code] || 'Hôm nay'), 'Nha Trang · ' + (forecast.timezone || '')),
      ),
    )
    const row = el('div', 'hub-forecast')
    for (const day of days) {
      const date = new Date(day.date + 'T12:00:00')
      row.append(
        el(
          'div',
          'hub-forecast-day',
          el('small', '', date.toLocaleDateString('vi-VN', { weekday: 'short' })),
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
      return el('p', 'hub-football-line', el('small', '', label), el('span', '', prefix + ' ' + rival + score), el('small', '', date))
    }
    box.replaceChildren(line(last, 'Gần nhất'), line(next, 'Sắp tới'))
  } catch {
    box.textContent = 'Chưa tải được dữ liệu bóng đá.'
  }
}

function renderNews(items) {
  const box = $('#hub-news')
  if (!items.length) {
    box.textContent = 'Chưa có tin mới.'
    return
  }
  box.replaceChildren(
    ...items.slice(0, 16).map((item) => {
      const link = el('a', 'hub-news-item')
      link.href = item.link
      link.target = '_blank'
      link.rel = 'noopener'
      if (item.image) {
        const image = el('img')
        image.alt = ''
        image.loading = 'lazy'
        image.onerror = () => image.remove()
        image.src = item.image
        link.append(image)
      }
      link.append(
        el(
          'span',
          'hub-news-copy',
          el('strong', '', item.title),
          el('small', '', item.source + (item.time ? ' · ' + timeAgo(item.time) : '')),
        ),
      )
      return link
    }),
  )
}

async function loadNews() {
  const box = $('#hub-news')
  box.textContent = 'Đang tải tin…'
  let items = []
  try {
    items = await api('hub/news')
  } catch {
    items = []
  }
  if (!items.length) {
    try {
      const feeds = await Promise.all(
        NEWS_FEEDS.map(([source, url]) =>
          fetch('https://api.rss2json.com/v1/api.json?rss_url=' + encodeURIComponent(url))
            .then((r) => r.json())
            .then((data) => (data.items || []).slice(0, 8).map((entry) => ({
              title: entry.title,
              link: entry.link,
              source,
              image: entry.thumbnail || '',
              time: entry.pubDate ? new Date(entry.pubDate.replace(' ', 'T') + '+07:00').getTime() / 1000 : 0,
            })))
            .catch(() => []),
        ),
      )
      items = feeds.flat().sort((a, b) => b.time - a.time)
    } catch {
      items = []
    }
  }
  renderNews(items)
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
  $('#hub-news-refresh').onclick = () => loadNews()
  $('#hub-weather-refresh').onclick = () => loadWeather()
  // Refresh the weather and football card every 10 minutes while the hub is open.
  clearInterval(newsTimer)
  newsTimer = setInterval(() => {
    if (!$('#hub').hidden) {
      loadWeather()
      loadFootball()
    }
  }, 600000)
}
