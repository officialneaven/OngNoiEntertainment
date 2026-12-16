import { $, el, button, icon } from './ui.js'

const TEAM = '360'
const LEAGUE = 'eng.1'
const ESPN = 'https://site.api.espn.com/apis/site/v2/sports/soccer/' + LEAGUE
const STANDINGS = 'https://site.api.espn.com/apis/v2/sports/soccer/' + LEAGUE + '/standings'
const STAT_LABELS = {
  possessionPct: 'Kiểm soát bóng (%)',
  totalShots: 'Số cú sút',
  shotsOnTarget: 'Sút trúng đích',
  shotPct: 'Tỷ lệ sút vào (%)',
  wonCorners: 'Phạt góc',
  foulsCommitted: 'Lỗi',
  yellowCards: 'Thẻ vàng',
  redCards: 'Thẻ đỏ',
  offsides: 'Việt vị',
  saves: 'Cứu thua',
  penaltyKickGoals: 'Bàn penalty',
}

let cache = null
let fetched = 0
let gameTab = 'results'
let data = null

const seasonYear = () => {
  const now = new Date()
  return now.getMonth() >= 6 ? now.getFullYear() : now.getFullYear() - 1
}
const logo = (team) => team?.logo || team?.logos?.[0]?.href || ''
const side = (team) => ({
  id: team?.id,
  name: team?.displayName || team?.name || '',
  short: team?.shortDisplayName || team?.abbreviation || '',
  logo: logo(team),
})
const scoreOf = (value) => (value && typeof value === 'object' ? value.displayValue ?? value.value ?? '' : value ?? '')
const when = (iso, withTime = true) => {
  const date = new Date(iso)
  if (!withTime) return date.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric' })
  return date.toLocaleString('vi-VN', { weekday: 'short', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function normalizeEvent(event) {
  const competition = event.competitions?.[0] || {}
  const status = competition.status?.type || {}
  const sides = {}
  for (const competitor of competition.competitors || []) {
    sides[competitor.homeAway] = {
      ...side(competitor.team),
      score: scoreOf(competitor.score),
      winner: Boolean(competitor.winner),
    }
  }
  return {
    id: event.id,
    date: event.date || competition.date,
    name: event.name,
    state: status.state || 'pre',
    detail: status.detail || status.shortDetail || '',
    venue: competition.venue?.fullName || '',
    home: sides.home || {},
    away: sides.away || {},
  }
}

async function getJson(url) {
  const response = await fetch(url)
  if (!response.ok) throw Error('ESPN ' + response.status)
  return response.json()
}

export async function manutd(force = false) {
  if (!force && cache && Date.now() - fetched < 300000) return cache
  const season = seasonYear()
  const [schedule, standings] = await Promise.all([
    getJson(ESPN + '/teams/' + TEAM + '/schedule?season=' + season),
    getJson(STANDINGS + '?season=' + season).catch(() => null),
  ])
  const events = (schedule.events || []).map(normalizeEvent).sort((a, b) => String(a.date).localeCompare(String(b.date)))
  // The team schedule only lists completed matches. Scan the league scoreboard
  // for the next days, in parallel weekly batches, to find upcoming fixtures.
  const fixtures = []
  const now = new Date()
  now.setUTCHours(0, 0, 0, 0)
  for (let offset = 0; offset < 60 && fixtures.length < 4; offset += 7) {
    const dates = []
    for (let d = offset; d < Math.min(offset + 7, 60); d++) {
      const day = new Date(now.getTime() + d * 86400000)
      dates.push(String(day.getUTCFullYear()) + String(day.getUTCMonth() + 1).padStart(2, '0') + String(day.getUTCDate()).padStart(2, '0'))
    }
    const pages = await Promise.all(dates.map((date) => getJson(ESPN + '/scoreboard?dates=' + date).catch(() => null)))
    for (const page of pages) {
      for (const event of page?.events || []) {
        const match = normalizeEvent(event)
        if (match.state !== 'pre' || (match.home.id !== TEAM && match.away.id !== TEAM)) continue
        if (!fixtures.some((item) => item.id === match.id)) fixtures.push(match)
      }
    }
  }
  fixtures.sort((a, b) => String(a.date).localeCompare(String(b.date)))
  const entries = standings?.children?.[0]?.standings?.entries || []
  const table = entries.map((entry, index) => {
    const stats = Object.fromEntries((entry.stats || []).map((stat) => [stat.name, stat.displayValue]))
    return {
      rank: Number(stats.rank) || index + 1,
      team: side(entry.team),
      played: stats.gamesPlayed || '',
      win: stats.wins || '',
      draw: stats.ties || '',
      loss: stats.losses || '',
      gf: stats.pointsFor || '',
      ga: stats.pointsAgainst || '',
      points: stats.points || '',
      highlight: entry.team?.id === TEAM,
    }
  })
  const position = table.find((row) => row.highlight)
  cache = {
    team: {
      name: schedule.team?.displayName || 'Manchester United',
      logo: logo(schedule.team),
      record: schedule.team?.recordSummary || '',
      season: schedule.season?.displayName || '',
      position: position?.rank || null,
    },
    results: events.filter((event) => event.state === 'post').reverse(),
    fixtures,
    standings: table,
  }
  fetched = Date.now()
  return cache
}

function teamBadge(info, withName = true) {
  const wrap = el('span', 'football-badge')
  if (info.logo) {
    const img = el('img')
    img.alt = ''
    img.loading = 'lazy'
    img.onerror = () => img.remove()
    img.src = info.logo
    wrap.append(img)
  }
  if (withName) wrap.append(el('span', '', info.name || info.short || ''))
  return wrap
}

function matchCard(match, open) {
  const node = button('panel hub-match', () => open(match))
  const shortBadge = (info) => {
    const wrap = el('span', 'football-badge')
    if (info.logo) {
      const img = el('img')
      img.alt = ''
      img.loading = 'lazy'
      img.onerror = () => img.remove()
      img.src = info.logo
      wrap.append(img)
    }
    wrap.append(el('span', '', info.short || info.name || ''))
    return wrap
  }
  const middle = el('span', 'hub-match-mid')
  middle.append(el('strong', '', match.state === 'post' ? (match.home.score ?? '') + ' – ' + (match.away.score ?? '') : 'Sắp tới'))
  middle.append(el('small', '', when(match.date)))
  node.append(shortBadge(match.home), middle, shortBadge(match.away))
  if (match.state === 'pre' && match.venue) node.title = match.venue
  return node
}

function standingsTable(rows) {
  const table = el('table', 'football-table')
  const head = el('thead')
  const headRow = el('tr')
  for (const label of ['#', 'Đội', 'Trận', 'Thắng', 'Hòa', 'Thua', 'Bàn thắng', 'Điểm']) headRow.append(el('th', '', label))
  head.append(headRow)
  const body = el('tbody')
  for (const row of rows) {
    const tr = el('tr', row.highlight ? 'highlight' : '')
    tr.append(
      el('td', '', String(row.rank)),
      el('td', 'football-table-team', teamBadge(row.team)),
      el('td', '', String(row.played)),
      el('td', '', String(row.win)),
      el('td', '', String(row.draw)),
      el('td', '', String(row.loss)),
      el('td', '', row.gf + '–' + row.ga),
      el('td', '', el('strong', '', String(row.points))),
    )
    body.append(tr)
  }
  table.append(head, body)
  return table
}

function renderFootball() {
  const main = $('#football-body')
  if (!data) return
  const hero = el('section', 'panel football-hero')
  const info = el(
    'div',
    'football-hero-copy',
    el('h2', '', data.team.name),
    el(
      'p',
      'meta',
      data.team.season || '',
      data.team.position ? el('span', 'badge', 'Hạng ' + data.team.position) : '',
      data.team.record ? el('span', '', 'Thành tích ' + data.team.record) : '',
    ),
  )
  if (data.team.logo) {
    const img = el('img')
    img.alt = ''
    img.src = data.team.logo
    img.onerror = () => img.remove()
    hero.append(img)
  }
  hero.append(info)
  const reload = button('outline', () => showFootball(true), icon('refresh-cw'), 'Tải lại')
  hero.append(reload)

  const tabs = el('div', 'football-tabs')
  for (const [key, label] of [['results', 'Kết quả'], ['fixtures', 'Lịch thi đấu'], ['table', 'Bảng xếp hạng']]) {
    tabs.append(button(gameTab === key ? 'football-tab active' : 'football-tab', () => { gameTab = key; renderFootball() }, label))
  }

  const content = el('div', 'football-content')
  if (gameTab === 'results') {
    if (!data.results.length) content.append(el('p', '', 'Chưa có kết quả.'))
    for (const match of data.results.slice(0, 10)) content.append(matchCard(match, openMatch))
  } else if (gameTab === 'fixtures') {
    if (!data.fixtures.length) content.append(el('p', '', 'Chưa có lịch thi đấu.'))
    for (const match of data.fixtures.slice(0, 8)) content.append(matchCard(match, openMatch))
  } else content.append(standingsTable(data.standings))

  main.replaceChildren(hero, tabs, content)
}

export function showFootball(force = false) {
  const main = $('#football-body')
  if (data && !force) return renderFootball()
  main.replaceChildren(el('p', 'status', 'Đang tải dữ liệu Manchester United…'))
  manutd(force)
    .then((result) => {
      data = result
      renderFootball()
    })
    .catch(() => main.replaceChildren(el('p', '', 'Chưa tải được dữ liệu bóng đá. Kiểm tra kết nối mạng rồi thử lại.')))
}

function lineupSection(roster) {
  const section = el('section', 'football-lineup panel')
  const head = el('h3', '', (roster.team?.displayName || '') + (roster.formation ? ' · ' + roster.formation : ''))
  const list = el('ul', 'football-players')
  for (const player of (roster.roster || []).filter((item) => item.starter)) {
    list.append(
      el(
        'li',
        '',
        el('span', 'football-number', String(player.jersey ?? '')),
        el('span', '', player.athlete?.displayName || player.athlete?.shortName || ''),
        el('small', '', player.athlete?.position?.abbreviation || player.position?.abbreviation || ''),
      ),
    )
  }
  const subs = (roster.roster || []).filter((item) => !item.starter)
  section.append(head, list)
  if (subs.length) {
    const details = el('details', 'football-subs')
    details.append(el('summary', '', 'Dự bị (' + subs.length + ')'))
    const subList = el('ul', 'football-players')
    for (const player of subs) {
      subList.append(
        el(
          'li',
          '',
          el('span', 'football-number', String(player.jersey ?? '')),
          el('span', '', player.athlete?.displayName || player.athlete?.shortName || ''),
          el('small', '', player.athlete?.position?.abbreviation || player.position?.abbreviation || ''),
        ),
      )
    }
    details.append(subList)
    section.append(details)
  }
  return section
}

async function openMatch(match) {
  const dialog = $('#match-dialog')
  const body = $('#match-body')
  $('#match-title').textContent = match.home.name + ' – ' + match.away.name
  body.replaceChildren(el('p', 'status', 'Đang tải chi tiết trận đấu…'))
  if (!dialog.open) dialog.showModal()
  try {
    const summary = await getJson(ESPN + '/summary?event=' + encodeURIComponent(match.id))
    const header = summary.header?.competitions?.[0] || {}
    const status = header.status?.type?.detail || match.detail
    const scoreboard = el('div', 'football-score')
    for (const competitor of header.competitors || []) {
      const info = side(competitor.team)
      const score = scoreOf(competitor.score)
      scoreboard.append(
        el(
          'div',
          'football-score-team',
          teamBadge(info),
          el('strong', 'football-score-line', String(score ?? '')),
        ),
      )
    }
    scoreboard.append(el('p', 'status', status + ' · ' + when(match.date) + (match.venue ? ' · ' + match.venue : '')))

    const teams = summary.boxscore?.teams || []
    const stats = teams.map((team) => Object.fromEntries((team.statistics || []).map((stat) => [stat.name, stat.displayValue])))
    const statBox = el('section', 'football-stats panel')
    statBox.append(el('h3', '', 'Thống kê trận đấu'))
    if (stats.length >= 2) {
      const table = el('table', 'football-table football-stats-table')
      for (const name of Object.keys(STAT_LABELS)) {
        const home = stats[0][name]
        const away = stats[1][name]
        if (home === undefined && away === undefined) continue
        table.append(
          el('tr', '', el('td', '', home ?? '–'), el('td', 'football-stat-label', STAT_LABELS[name]), el('td', '', away ?? '–')),
        )
      }
      statBox.append(table)
    }

    const lineups = el('div', 'football-lineups')
    for (const roster of summary.rosters || []) lineups.append(lineupSection(roster))

    body.replaceChildren(scoreboard, statBox, lineups)
  } catch {
    body.replaceChildren(el('p', '', 'Chưa tải được chi tiết trận đấu. Hãy thử lại.'))
  }
}

export function initFootball() {
  const refresh = $('#football-refresh')
  if (refresh) refresh.onclick = () => showFootball(true)
  const close = $('#match-close')
  if (close) close.onclick = () => $('#match-dialog').close()
}
