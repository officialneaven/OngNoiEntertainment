import { $, el, button, icon, retry, tabList, skeletonLines, skeletonCards } from './ui.js'

const TEAM = '360'
const LEAGUE = 'eng.1'
const ESPN = 'https://site.api.espn.com/apis/site/v2/sports/soccer/' + LEAGUE
const STANDINGS = 'https://site.api.espn.com/apis/v2/sports/soccer/' + LEAGUE + '/standings'
const ROSTER = ESPN + '/teams/' + TEAM + '/roster'
const TEAM_STATS = 'https://sports.core.api.espn.com/v2/sports/soccer/leagues/' + LEAGUE + '/seasons/'
const WIKI = 'https://en.wikipedia.org/w/api.php?action=query&format=json&origin=*&redirects=1&prop=pageimages&piprop=thumbnail&pithumbsize=240&titles='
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
const POS_LABEL = { G: 'Thủ môn', D: 'Hậu vệ', M: 'Tiền vệ', F: 'Tiền đạo' }
const POS_ORDER = { G: 0, D: 1, M: 2, F: 3 }
const STAT_GROUPS = [
  {
    title: 'Tổng quan',
    items: [
      ['appearances', 'Trận đã đấu'],
      ['wins', 'Thắng'],
      ['draws', 'Hòa'],
      ['losses', 'Thua'],
      ['goalDifference', 'Hiệu số bàn thắng'],
      ['cleanSheet', 'Giữ sạch lưới'],
    ],
  },
  {
    title: 'Tấn công',
    items: [
      ['totalGoals', 'Bàn thắng'],
      ['goalsConceded', 'Bàn thua'],
      ['possessionPct', 'Kiểm soát bóng (%)'],
      ['totalShots', 'Cú sút'],
      ['shotsOnTarget', 'Sút trúng đích'],
      ['totalPasses', 'Đường chuyền'],
      ['passPct', 'Chuyền thành công (%)'],
      ['wonCorners', 'Phạt góc'],
      ['offsides', 'Việt vị'],
    ],
  },
  {
    title: 'Phòng ngự',
    items: [
      ['saves', 'Cứu thua'],
      ['effectiveTackles', 'Tắc bóng thắng'],
      ['interceptions', 'Cắt bóng'],
      ['foulsCommitted', 'Lỗi'],
      ['yellowCards', 'Thẻ vàng'],
      ['redCards', 'Thẻ đỏ'],
    ],
  },
]
const RATIO_PCT = new Set(['passPct'])

let cache = null
let fetched = 0
let gameTab = 'results'
let data = null
let photosFor = null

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

let pending
export async function manutd(force = false) {
  if (!force && cache && Date.now() - fetched < 300000) return cache
  if (!pending) pending = fetchTeam().finally(() => { pending = null })
  return pending
}

async function fetchTeam() {
  const season = seasonYear()
  const [schedule, standings, roster, stats] = await Promise.all([
    getJson(ESPN + '/teams/' + TEAM + '/schedule?season=' + season),
    getJson(STANDINGS + '?season=' + season).catch(() => null),
    getJson(ROSTER).catch(() => null),
    getJson(TEAM_STATS + season + '/types/1/teams/' + TEAM + '/statistics').catch(() => null),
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
  const players = (roster?.athletes || [])
    .map((player) => ({
      id: player.id,
      name: player.displayName || player.fullName || '',
      number: player.jersey ?? '',
      position: player.position?.abbreviation || '',
      age: player.age ?? '',
      nation: player.citizenship || '',
      flag: player.flag?.href || '',
      photo: player.headshot?.href || '',
    }))
    .sort((a, b) => (POS_ORDER[a.position] ?? 9) - (POS_ORDER[b.position] ?? 9) || Number(a.number) - Number(b.number))
  const statMap = {}
  for (const category of stats?.splits?.categories || []) {
    for (const stat of category.stats || []) statMap[stat.name] = stat
  }
  const teamStats = STAT_GROUPS.map((group) => ({
    title: group.title,
    items: group.items
      .filter(([name]) => statMap[name])
      .map(([name, label]) => {
        const stat = statMap[name]
        let value = stat.displayValue ?? ''
        if (RATIO_PCT.has(name) && typeof stat.value === 'number') value = Math.round(stat.value * 1000) / 10 + '%'
        return { label, value }
      }),
  })).filter((group) => group.items.length)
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
    players,
    teamStats,
  }
  fetched = Date.now()
  return cache
}

function teamBadge(info, label = info.name || info.short || '') {
  const wrap = el('span', 'football-badge')
  if (info.logo) {
    const img = el('img')
    img.alt = ''
    img.loading = 'lazy'
    img.onerror = () => img.remove()
    img.src = info.logo
    wrap.append(img)
  }
  if (label) {
    wrap.title = info.name || label
    wrap.append(el('span', '', label))
  }
  return wrap
}

const RESULT_LABEL = { W: 'Thắng', D: 'Hòa', L: 'Thua' }
const dateParts = (iso) => {
  const date = new Date(iso)
  return {
    date: date.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit' }),
    weekday: date.toLocaleDateString('vi-VN', { weekday: 'short' }),
    time: date.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' }),
  }
}
function resultOf(match) {
  if (match.state !== 'post') return ''
  const home = Number(match.home.score)
  const away = Number(match.away.score)
  if (Number.isNaN(home) || Number.isNaN(away)) return ''
  if (home === away) return 'D'
  return home > away === (match.home.id === TEAM) ? 'W' : 'L'
}
function resultBadge(match) {
  const result = resultOf(match)
  const badge = el('span', 'football-row-result', RESULT_LABEL[result] || '')
  badge.dataset.result = result || 'N'
  return badge
}
function crest(info) {
  const img = el('img')
  img.alt = ''
  img.loading = 'lazy'
  img.onerror = () => img.remove()
  img.src = info.logo || ''
  return img
}
function matchCard(match, open) {
  const parts = dateParts(match.date)
  return button(
    'football-match-card content-card',
    () => open(match),
    el('span', 'football-row-date', parts.weekday + ' ' + parts.date),
    teamBadge(match.home, match.home.short || match.home.name),
    el(match.state === 'post' ? 'span' : 'time', 'football-row-score', match.state === 'post' ? (match.home.score ?? '') + ' – ' + (match.away.score ?? '') : parts.time),
    teamBadge(match.away, match.away.short || match.away.name),
    resultBadge(match),
  )
}
function summaryStrip(rows) {
  const games = rows.slice(0, 20)
  let win = 0
  let draw = 0
  let loss = 0
  let goalsFor = 0
  let goalsAgainst = 0
  for (const match of games) {
    const result = resultOf(match)
    if (result === 'W') win += 1
    else if (result === 'D') draw += 1
    else if (result === 'L') loss += 1
    const home = Number(match.home.score)
    const away = Number(match.away.score)
    if (!Number.isNaN(home) && !Number.isNaN(away)) {
      if (match.home.id === TEAM) {
        goalsFor += home
        goalsAgainst += away
      } else {
        goalsFor += away
        goalsAgainst += home
      }
    }
  }
  const diff = goalsFor - goalsAgainst
  const cells = [
    ['Trận', games.length],
    ['Thắng', win],
    ['Hòa', draw],
    ['Thua', loss],
    ['Bàn thắng', goalsFor],
    ['Bàn thua', goalsAgainst],
    ['Hiệu số', (diff > 0 ? '+' : '') + diff],
  ]
  return el(
    'div',
    'football-summary',
    ...cells.map(([label, value]) => el('div', '', el('small', '', label), el('strong', '', String(value)))),
  )
}
function standingsTable(rows) {
  const table = el('table', 'football-table football-standings-table')
  const head = el('thead')
  const headRow = el('tr')
  for (const label of ['#', 'Đội', 'Trận', 'Điểm']) headRow.append(el('th', '', label))
  head.append(headRow)
  const body = el('tbody')
  for (const row of rows) {
    const tr = el('tr', row.highlight ? 'highlight' : '')
    tr.append(
      el('td', '', String(row.rank)),
      el('td', 'football-table-team', teamBadge(row.team, row.team.short || row.team.name)),
      el('td', '', String(row.played)),
      el('td', '', el('strong', '', String(row.points))),
    )
    body.append(tr)
  }
  table.append(head, body)
  return table
}
function standingsSide() {
  const card = el('section', 'football-side-panel panel')
  const league = el('span', 'badge', 'Ngoại hạng Anh')
  league.title = data.team.season || ''
  const head = el('div', 'football-side-head', el('h3', '', 'Bảng xếp hạng'), league)
  const body = el('div', 'football-side-body')
  if (!data.standings.length) body.append(el('p', 'status', 'Chưa có bảng xếp hạng.'))
  else body.append(standingsTable(data.standings))
  card.append(head, body)
  return card
}
function playerPhoto(player) {
  const wrap = el('span', 'football-player-photo-wrap')
  const placeholder = () => el('span', 'football-player-photo football-player-photo-empty', icon('shirt'))
  if (player.photo) {
    const img = el('img', 'football-player-photo')
    img.alt = ''
    img.loading = 'lazy'
    img.onerror = () => img.replaceWith(placeholder())
    img.src = player.photo
    wrap.append(img)
  } else wrap.append(placeholder())
  if (player.number) wrap.append(el('span', 'football-player-number', String(player.number)))
  return wrap
}
async function loadPlayerPhotos() {
  if (photosFor === data || !data?.players?.length) return
  const team = data
  photosFor = team
  const names = team.players.filter((player) => !player.photo).map((player) => player.name).filter(Boolean)
  if (!names.length) return
  try {
    const result = await getJson(WIKI + encodeURIComponent(names.slice(0, 50).join('|')))
    const query = result?.query || {}
    const alias = new Map()
    for (const item of query.normalized || []) alias.set(item.from, item.to)
    for (const item of query.redirects || []) alias.set(item.from, item.to)
    const titles = new Map()
    for (const page of Object.values(query.pages || {})) {
      if (page?.thumbnail?.source) titles.set(page.title, page.thumbnail.source)
    }
    if (team !== data) return
    for (const player of team.players) {
      if (player.photo) continue
      let title = player.name
      for (let i = 0; i < 3 && alias.has(title); i++) title = alias.get(title)
      player.photo = titles.get(title) || ''
    }
    if (gameTab === 'players' && $('#football-details')) renderFootballBody($('#football-details'))
  } catch {
    /* Keep the shirt placeholder when Wikipedia is unavailable. */
  }
}
function playerNation(player) {
  const nation = el('span', 'football-player-nation')
  if (player.flag) nation.append(crest({ logo: player.flag }))
  nation.append(el('span', '', player.nation || '–'))
  return nation
}
function playersGrid(players) {
  const list = el('div', 'football-squad card-grid')
  for (const player of players) {
    const name = el('strong', 'football-player-name', player.name)
    name.title = player.name
    const position = el('span', 'football-player-position',
      el('span', '', POS_LABEL[player.position] || player.position || '–'))
    if (player.age) position.append(el('span', 'football-player-age', player.age + ' tuổi'))
    const info = el('span', 'football-player-info', name, position, playerNation(player))
    list.append(el('div', 'football-player-card content-card', playerPhoto(player), info))
  }
  return list
}

function statsGrid(groups) {
  const grid = el('div', 'football-stat-grid card-grid')
  for (const group of groups) {
    for (const item of group.items) {
      grid.append(el('div', 'football-stat-card content-card',
        el('small', '', group.title), el('strong', '', item.value), el('span', '', item.label)))
    }
  }
  return grid
}
function nextMatchCard(next) {
  const card = el('section', 'football-next panel')
  card.append(el('div', 'football-next-head', el('span', '', 'Trận tới')))
  if (!next) {
    card.append(el('p', 'status', 'Chưa có lịch trận tới.'))
    return card
  }
  const parts = dateParts(next.date)
  const team = (info) =>
    el('span', 'football-next-team', info.logo ? crest(info) : '', el('span', '', info.short || info.name))
  card.append(
    el('div', 'football-next-teams', team(next.home), el('div', 'football-next-time', el('strong', '', parts.time), el('small', '', parts.weekday + ' ' + parts.date)), team(next.away)),
  )
  const diff = Math.max(0, new Date(next.date).getTime() - Date.now())
  const countdown = [
    ['Ngày', Math.floor(diff / 86400000)],
    ['Giờ', Math.floor((diff % 86400000) / 3600000)],
    ['Phút', Math.floor((diff % 3600000) / 60000)],
  ]
  card.append(
    el('div', 'football-countdown', ...countdown.map(([label, value]) => el('div', '', el('strong', '', String(value)), el('small', '', label)))),
    (() => {
      const open = button('primary square', () => openMatch(next), icon('arrow-up-right'))
      open.setAttribute('aria-label', 'Xem chi tiết trận tới')
      open.title = 'Xem chi tiết trận tới'
      return open
    })(),
  )
  return card
}

function renderFootball() {
  const main = $('#football-body')
  if (!data) return
  const heroTop = el('div', 'football-hero-top')
  if (data.team.logo) heroTop.append(crest(data.team))
  const heroCopy = el('div', 'football-hero-copy', el('h2', '', data.team.name))
  if (data.team.position) heroCopy.append(el('p', 'meta', el('span', 'badge', 'Hạng ' + data.team.position)))
  heroTop.append(heroCopy)
  const reload = button('football-refresh square', () => showFootball(true), icon('refresh-cw'))
  reload.setAttribute('aria-label', 'Tải lại dữ liệu bóng đá')
  heroTop.append(reload)

  const hero = el('section', 'football-hero', heroTop)
  const panel = el('section', 'football-panel panel')
  const body = el('div', 'football-tab-body')
  body.id = 'football-details'
  const tabs = tabList(body, 'Manchester United', [
    ['results', 'Kết quả'], ['fixtures', 'Lịch thi đấu'], ['players', 'Cầu thủ'], ['stats', 'Thống kê'],
  ], gameTab, (key) => {
    gameTab = key
    renderFootballBody(body)
  })
  panel.append(tabs, body)
  renderFootballBody(body)
  const mainCol = el('div', 'football-main', hero, panel)
  const side = el('aside', 'football-side', standingsSide(), nextMatchCard(data.fixtures[0]))
  main.replaceChildren(el('div', 'football-layout', mainCol, side))
}

function renderFootballBody(panel) {
  panel.replaceChildren()
  const content = el('div', 'football-content')
  if (gameTab === 'results' || gameTab === 'fixtures') {
    const matches = gameTab === 'results' ? data.results.slice(0, 10) : data.fixtures.slice(0, 8)
    if (gameTab === 'results' && data.results.length) panel.append(summaryStrip(data.results))
    if (!matches.length) {
      content.append(el('p', 'status', gameTab === 'results' ? 'Chưa có kết quả.' : 'Chưa có lịch thi đấu.'))
    } else {
      const grid = el('div', 'football-fixtures card-grid')
      for (const match of matches) grid.append(matchCard(match, openMatch))
      content.append(grid)
    }
  } else if (gameTab === 'players') {
    if (!data.players.length) content.append(el('p', 'status', 'Chưa có danh sách cầu thủ.'))
    else {
      content.append(playersGrid(data.players))
      loadPlayerPhotos()
    }
  } else if (!data.teamStats.length) {
    content.append(el('p', 'status', 'Chưa có số liệu thống kê.'))
  } else {
    content.append(statsGrid(data.teamStats))
  }
  panel.append(content)
}

function footballSkeleton() {
  return el(
    'div',
    'football-layout',
    el(
      'div',
      'football-main',
      el('span', 'skeleton skeleton-hero'),
      el('section', 'football-panel panel', skeletonCards(6)),
    ),
    el(
      'aside',
      'football-side',
      el('section', 'football-side-panel panel skeleton skeleton-side'),
      el('section', 'football-side-panel panel skeleton skeleton-side'),
    ),
  )
}

export function showFootball(force = false) {
  const main = $('#football-body')
  if (data && !force) return renderFootball()
  main.replaceChildren(footballSkeleton())
  manutd(force)
    .then((result) => {
      data = result
      renderFootball()
    })
    .catch(() => {
      const notice = el('div', 'panel load-error')
      retry(notice, Error('Chưa tải được dữ liệu bóng đá.'), () => showFootball(true))
      if (data) {
        renderFootball()
        main.prepend(notice)
      } else main.replaceChildren(notice)
    })
}

function lineupSection(roster) {
  const section = el('section', 'football-lineup panel')
  const head = el('h3', '', (roster.team?.displayName || '') + (roster.formation ? ' · ' + roster.formation : ''))
  const list = el('div', 'football-players')
  for (const player of (roster.roster || []).filter((item) => item.starter)) {
    list.append(
      el(
        'div',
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
    const subList = el('div', 'football-players')
    for (const player of subs) {
      subList.append(
        el(
          'div',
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
  body.replaceChildren(skeletonLines(4))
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
  const close = $('#match-close')
  if (close) close.onclick = () => $('#match-dialog').close()
}
