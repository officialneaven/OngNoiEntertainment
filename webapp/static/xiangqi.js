// Cờ tướng: bàn cờ, luật cờ, cờ thế và đấu với máy Pikafish.
import { $, all, el, button, icon, selected, api, stored, store, staticSite } from './ui.js'

const START_FEN = 'rnbakabnr/9/1c5c1/p1p1p1p1p/9/9/P1P1P1P1P/1C5C1/9/RNBAKABNR w - - 0 1'
const NAMES = {
  vi: { k: 'Tướng', a: 'Sĩ', b: 'Tượng', n: 'Mã', r: 'Xe', c: 'Pháo', p: 'Chốt', level: 'bình', up: 'tấn', down: 'thoái' },
}
const LEVELS = { 300: 'Dễ', 900: 'Vừa', 2000: 'Khó' }

const isRed = (piece) => piece === piece.toUpperCase()

// ---------- FEN ----------
function parseFen(fen) {
  const [placement, side] = fen.trim().split(/\s+/)
  const board = new Array(90).fill('')
  let row = 0
  let col = 0
  for (const ch of placement) {
    if (ch === '/') {
      row += 1
      col = 0
    } else if (ch >= '1' && ch <= '9') col += Number(ch)
    else {
      board[row * 9 + col] = ch
      col += 1
    }
  }
  return { board, side: side === 'b' ? 'b' : 'r' }
}

function fenOf(state) {
  let out = ''
  for (let r = 0; r < 10; r += 1) {
    let empty = 0
    for (let c = 0; c < 9; c += 1) {
      const piece = state.board[r * 9 + c]
      if (piece) {
        if (empty) out += empty
        empty = 0
        out += piece
      } else empty += 1
    }
    if (empty) out += empty
    if (r < 9) out += '/'
  }
  return out + ' ' + (state.side === 'b' ? 'b' : 'w') + ' - - 0 1'
}

// ---------- Luật cờ ----------
const ORTHO = [
  [-1, 0],
  [1, 0],
  [0, -1],
  [0, 1],
]
const HORSE = [
  [-2, -1, -1, 0],
  [-2, 1, -1, 0],
  [2, -1, 1, 0],
  [2, 1, 1, 0],
  [-1, -2, 0, -1],
  [1, -2, 0, -1],
  [-1, 2, 0, 1],
  [1, 2, 0, 1],
]

const inBoard = (row, col) => row >= 0 && row < 10 && col >= 0 && col < 9

function inPalace(red, row, col) {
  if (col < 3 || col > 5) return false
  return red ? row >= 7 : row <= 2
}

function pseudoMoves(board, from) {
  const piece = board[from]
  if (!piece) return []
  const red = isRed(piece)
  const type = piece.toLowerCase()
  const row = Math.floor(from / 9)
  const col = from % 9
  const moves = []
  const push = (r, c) => {
    if (!inBoard(r, c)) return
    const target = board[r * 9 + c]
    if (target && isRed(target) === red) return
    moves.push(r * 9 + c)
  }

  if (type === 'r' || type === 'c') {
    for (const [dr, dc] of ORTHO) {
      let r = row + dr
      let c = col + dc
      let jumped = false
      while (inBoard(r, c)) {
        const target = board[r * 9 + c]
        if (type === 'r') {
          if (!target) moves.push(r * 9 + c)
          else {
            if (isRed(target) !== red) moves.push(r * 9 + c)
            break
          }
        } else if (!jumped) {
          if (!target) moves.push(r * 9 + c)
          else jumped = true
        } else if (target) {
          if (isRed(target) !== red) moves.push(r * 9 + c)
          break
        }
        r += dr
        c += dc
      }
    }
  } else if (type === 'n') {
    for (const [dr, dc, lr, lc] of HORSE) {
      if (!inBoard(row + lr, col + lc) || board[(row + lr) * 9 + col + lc]) continue
      push(row + dr, col + dc)
    }
  } else if (type === 'b') {
    for (const [dr, dc] of [
      [-2, -2],
      [-2, 2],
      [2, -2],
      [2, 2],
    ]) {
      const r = row + dr
      const c = col + dc
      if (!inBoard(r, c)) continue
      if (board[(row + dr / 2) * 9 + col + dc / 2]) continue
      if (red ? r < 5 : r > 4) continue
      push(r, c)
    }
  } else if (type === 'a') {
    for (const [dr, dc] of [
      [-1, -1],
      [-1, 1],
      [1, -1],
      [1, 1],
    ]) {
      if (inPalace(red, row + dr, col + dc)) push(row + dr, col + dc)
    }
  } else if (type === 'k') {
    for (const [dr, dc] of ORTHO) {
      if (inPalace(red, row + dr, col + dc)) push(row + dr, col + dc)
    }
    for (const dr of [-1, 1]) {
      let r = row + dr
      while (inBoard(r, col)) {
        const target = board[r * 9 + col]
        if (target) {
          if (target.toLowerCase() === 'k' && isRed(target) !== red) moves.push(r * 9 + col)
          break
        }
        r += dr
      }
    }
  } else if (type === 'p') {
    push(row + (red ? -1 : 1), col)
    if (red ? row <= 4 : row >= 5) {
      push(row, col - 1)
      push(row, col + 1)
    }
  }
  return moves
}

function kingFacing(board) {
  const redKing = board.indexOf('K')
  const blackKing = board.indexOf('k')
  if (redKing < 0 || blackKing < 0 || redKing % 9 !== blackKing % 9) return false
  const from = Math.min(redKing, blackKing)
  const to = Math.max(redKing, blackKing)
  for (let i = from + 9; i < to; i += 9) if (board[i]) return false
  return true
}

function inCheck(board, red) {
  const king = board.indexOf(red ? 'K' : 'k')
  if (king < 0 || kingFacing(board)) return true
  for (let i = 0; i < 90; i += 1) {
    const piece = board[i]
    if (!piece || isRed(piece) === red) continue
    if (pseudoMoves(board, i).includes(king)) return true
  }
  return false
}

function applyMove(state, from, to) {
  const board = state.board.slice()
  board[to] = board[from]
  board[from] = ''
  return { board, side: state.side === 'r' ? 'b' : 'r' }
}

function legalMoves(state, from) {
  const piece = state.board[from]
  if (!piece || isRed(piece) !== (state.side === 'r')) return []
  return pseudoMoves(state.board, from).filter((to) => !inCheck(applyMove(state, from, to).board, state.side === 'r'))
}

function anyLegalMove(state) {
  for (let i = 0; i < 90; i += 1) {
    const piece = state.board[i]
    if (!piece || isRed(piece) !== (state.side === 'r')) continue
    if (legalMoves(state, i).length) return true
  }
  return false
}

// ---------- Ghi biên bản ----------
const fileNumber = (red, col) => (red ? 9 - col : col + 1)
const algebraic = (index) => String.fromCharCode(97 + (index % 9)) + (9 - Math.floor(index / 9))
// Cờ thế ghi ô kiểu a0..i9 (hàng dưới cùng là 0).
const squareIndex = (name) => (9 - Number(name.slice(1))) * 9 + (name.charCodeAt(0) - 97)
// Pikafish dùng cùng tọa độ 0-based a0..i9 của bàn cờ.
const engineIndex = (name) => squareIndex(name)

function notation(board, from, to) {
  const names = NAMES.vi
  const piece = board[from] || 'p'
  const red = isRed(piece)
  const type = piece.toLowerCase()
  const rowFrom = Math.floor(from / 9)
  const rowTo = Math.floor(to / 9)
  const start = names[type] + ' ' + fileNumber(red, from % 9)
  const target = fileNumber(red, to % 9)
  if (rowFrom === rowTo) return start + ' ' + names.level + ' ' + target
  const forward = red ? rowTo < rowFrom : rowTo > rowFrom
  const amount = 'nba'.includes(type) ? target : Math.abs(rowTo - rowFrom)
  return start + ' ' + (forward ? names.up : names.down) + ' ' + amount
}

// ---------- Ván cờ ----------
const session = { kind: 'puzzle', id: null, name: '', puzzle: 0, start: START_FEN, moves: [], cursor: 0, selected: null }
let puzzles = []
let saved = []
let puzzleProgress = new Map()
let level = Number(stored('xq-level', 2000))
if (!LEVELS[level]) level = 2000
let thinking = false
let playing = null
let pendingSave = Promise.resolve()
let engineTurnId = 0
let engineAbort = null
let engineError = ''
let backendOk = !staticSite
let wasmWorker = null
let wasmReady = false
let wasmInitPromise = null

function stateAt(cursor) {
  let state = parseFen(session.start)
  for (let i = 0; i < cursor; i += 1) state = applyMove(state, session.moves[i].from, session.moves[i].to)
  return state
}

// ---------- Bàn cờ ----------
const boardEl = () => $('#xq-board')

function buildBoard() {
  const lines = []
  for (let y = 0; y <= 9; y += 1) lines.push('M0 ' + y + 'H8')
  for (let x = 0; x <= 8; x += 1) {
    if (x === 0 || x === 8) lines.push('M' + x + ' 0V9')
    else lines.push('M' + x + ' 0V4M' + x + ' 5V9')
  }
  lines.push('M3 0L5 2M5 0L3 2M3 7L5 9M5 7L3 9')
  const top = [1, 2, 3, 4, 5, 6, 7, 8, 9]
    .map((n, i) => '<text class="xq-coord" x="' + i + '" y="-0.61" text-anchor="middle" font-size="0.26">' + n + '</text>')
    .join('')
  const bottom = ['九', '八', '七', '六', '五', '四', '三', '二', '一']
    .map((n, i) => '<text class="xq-coord" x="' + i + '" y="9.82" text-anchor="middle" font-size="0.26">' + n + '</text>')
    .join('')
  boardEl().innerHTML =
    '<svg class="xq-grid" viewBox="-0.56 -0.94 9.12 10.88" fill="none" aria-hidden="true">' +
    '<rect class="xq-frame" x="-0.1" y="-0.1" width="8.2" height="9.2" fill="none" stroke-width="0.045" />' +
    '<path class="xq-line" d="' + lines.join('') + '" fill="none" stroke-width="0.025" />' +
    '<text x="2" y="4.69" text-anchor="middle" font-size="0.54">楚 河</text>' +
    '<text x="6" y="4.69" text-anchor="middle" font-size="0.54">漢 界</text>' +
    top + bottom +
    '</svg><div class="xq-field" id="xq-field"></div>'
}

const pieceUrl = (piece) => '/static/pieces/' + (isRed(piece) ? 'r' : 'b') + piece.toUpperCase() + '.svg'

function renderBoard(state, last) {
  const field = $('#xq-field')
  if (!field) return
  const targets = session.selected === null ? [] : legalMoves(state, session.selected)
  let html = ''
  for (let i = 0; i < 90; i += 1) {
    const piece = state.board[i]
    const cls = 'xq-sq xq-c' + (i % 9) + ' xq-r' + Math.floor(i / 9)
    const mark = targets.includes(i) ? ' data-move="1"' : ''
    const lastMark = last && (last.from === i || last.to === i) ? ' xq-last' : ''
    const pressed = session.selected === i ? ' aria-pressed="true"' : ' aria-pressed="false"'
    const disabled = thinking ? ' disabled' : ''
    const label = piece ? (isRed(piece) ? 'đỏ ' : 'đen ') + piece.toLowerCase() : 'trống'
    html +=
      '<button class="' + cls + lastMark + '"' + pressed + mark + ' data-i="' + i + '" aria-label="' +
      label + ' ô ' + algebraic(i) + '"' + disabled + '>' +
      (piece ? '<img src="' + pieceUrl(piece) + '" alt="" draggable="false">' : '') +
      '</button>'
  }
  field.innerHTML = html
}

// ---------- Giao diện ----------
function turnStatus(state) {
  const status = $('#xq-status')
  const side = state.side === 'r' ? 'Đỏ' : 'Đen'
  const label = engineError || (thinking ? 'Máy đang nghĩ…'
    : playing ? 'Đang phát lại ván cờ…'
    : !anyLegalMove(state) ? 'Hết ván · ' + side + ' hết nước đi'
    : session.selected !== null ? 'Ông đang đi quân · ' + side
    : 'Đến lượt Ông · ' + side)
  status.textContent = label
  if (thinking || playing || session.selected !== null) {
    const spinner = el('span', 'loading-spinner')
    spinner.setAttribute('aria-hidden', 'true')
    status.prepend(spinner)
  }
}

function render() {
  const state = stateAt(session.cursor)
  turnStatus(state)
  if (session.name) store('xq-active', {
    id: session.id, date: session.kind === 'puzzle' ? puzzles[session.puzzle]?.date : null, cursor: session.cursor,
  })
  renderBoard(state, session.cursor > 0 ? session.moves[session.cursor - 1] : null)
  $('#xq-step').textContent = session.cursor
  $('#xq-total').textContent = session.moves.length
  const bar = $('#xq-progress')
  bar.max = Math.max(session.moves.length, 1)
  bar.value = session.cursor
  renderMoves()
  all('#xq-first, #xq-prev').forEach((node) => (node.disabled = session.cursor === 0))
  all('#xq-next, #xq-last').forEach((node) => (node.disabled = session.cursor >= session.moves.length))
  $('#xq-undo').disabled = !session.cursor || thinking
  $('#xq-play').disabled = thinking || !session.moves.length
  $('#xq-undo').title = engineError || ''
}

function renderMoves() {
  const box = $('#xq-moves')
  if (!session.moves.length) {
    box.replaceChildren(el('p', 'xq-empty', 'Chưa có nước đi.'))
    return
  }
  let board = parseFen(session.start).board
  const rows = session.moves.map((move, i) => {
    const piece = board[move.from]
    const text = notation(board, move.from, move.to)
    const red = isRed(piece || 'p')
    const who = session.kind === 'game' ? (red ? 'Ông' : 'Máy') : red ? 'Đỏ' : 'Đen'
    board = board.slice()
    board[move.to] = board[move.from]
    board[move.from] = ''
    const node = button('xq-move', () => {
      stopPlaying()
      cancelEngine()
      session.cursor = i + 1
      session.selected = null
      render()
      maybeEngineMove()
    }, el('span', 'xq-num', String(i + 1)), el('span', 'xq-side ' + (red ? 'xq-red' : 'xq-black'), who), el('span', 'xq-text', text))
    node.setAttribute('aria-current', String(i + 1 === session.cursor))
    node.setAttribute('aria-label', 'Nước ' + (i + 1) + ': ' + who + ' đi ' + text)
    return node
  })
  box.replaceChildren(...rows)
  const active = box.querySelector('[aria-current="true"]')
  if (active && box.clientHeight) {
    const row = active.getBoundingClientRect()
    const list = box.getBoundingClientRect()
    if (row.top < list.top) box.scrollTop += row.top - list.top
    else if (row.bottom > list.bottom) box.scrollTop += row.bottom - list.bottom
  }
}

function renderLists() {
  const puzzleBox = $('#xq-puzzles')
  puzzleBox.replaceChildren(
    ...puzzles.map((puzzle, i) => {
      const progress = puzzleProgress.get(puzzle.date)
      const date = puzzle.date.slice(8) + '/' + puzzle.date.slice(5, 7)
      const row = el('div', 'xq-saved-row')
      row.append(
        button(
          'xq-item',
          () => openPuzzle(i),
          el('span', 'xq-item-name', date),
          el('small', '', progress ? 'Đang dở · ' + progress.cursor + ' nước' : 'Bài cờ thế'),
        ),
      )
      if (progress) {
        const remove = button('xq-delete', () => removeGame(progress.id), icon('x'), '')
        remove.setAttribute('aria-label', 'Xóa tiến độ cờ thế ' + date)
        row.append(remove)
      }
      return row
    }),
  )
  const savedBox = $('#xq-saved')
  if (!saved.length) {
    savedBox.replaceChildren(el('p', 'xq-empty', 'Chưa có ván nào.'))
  } else {
    savedBox.replaceChildren(
      ...saved.map((game) => {
        const row = el('div', 'xq-saved-row')
        row.append(
          button('xq-item', () => openGame(game), el('span', 'xq-item-name', game.name), el('small', '', game.moves.length + ' nước')),
          button('xq-delete', () => removeGame(game.id), icon('x'), ''),
        )
        row.lastChild.setAttribute('aria-label', 'Xóa ' + game.name)
        return row
      }),
    )
  }
}

function markActive() {
  all('#xq-puzzles .xq-item').forEach((node, i) => selected(node, session.kind === 'puzzle' && i === session.puzzle))
  all('#xq-saved .xq-item').forEach((node, i) => selected(node, session.kind === 'game' && saved[i]?.id === session.id))
}

// ---------- Chơi ----------
function play(from, to) {
  if (thinking) return false
  const state = stateAt(session.cursor)
  if (!legalMoves(state, from).includes(to)) return false
  if (session.cursor < session.moves.length) session.moves.length = session.cursor
  session.moves.push({ from, to })
  session.cursor = session.moves.length
  session.selected = null
  stopPlaying()
  if (session.kind === 'puzzle') {
    session.puzzleEdited = true
    session.id = 'puzzle-' + puzzles[session.puzzle].date
  }
  render()
  save(true)
  engineTurn()
  return true
}

function step(delta) {
  const next = Math.min(Math.max(session.cursor + delta, 0), session.moves.length)
  if (next === session.cursor) return
  cancelEngine()
  session.cursor = next
  session.selected = null
  render()
  if (session.kind === 'puzzle' && session.puzzleEdited) save()
  maybeEngineMove()
}

function cancelEngine() {
  engineTurnId += 1
  thinking = false
  engineError = ''
  if (engineAbort) {
    engineAbort.abort()
    engineAbort = null
  }
}

// Nếu đang đứng ở nước cuối và tới lượt đen thì gọi máy đi tiếp.
function maybeEngineMove() {
  if (playing || session.kind !== 'game') return
  if (session.cursor !== session.moves.length) return
  if (stateAt(session.cursor).side !== 'b') return
  engineTurn()
}

function updatePlayButton() {
  const label = playing ? 'Tạm dừng' : 'Chạy thử'
  $('#xq-play').replaceChildren(icon(playing ? 'pause' : 'play'), el('span', '', label))
  $('#xq-play').setAttribute('aria-label', label)
}

function stopPlaying() {
  if (playing) {
    clearInterval(playing)
    playing = null
    updatePlayButton()
    turnStatus(stateAt(session.cursor))
  }
}

function togglePlay() {
  if (playing) return stopPlaying()
  session.selected = null
  if (session.cursor >= session.moves.length) session.cursor = 0
  playing = setInterval(() => {
    if (session.cursor >= session.moves.length) return stopPlaying()
    step(1)
  }, 1000)
  updatePlayButton()
  render()
}

// ---------- WASM engine ----------
function initWasmEngine() {
  if (wasmInitPromise) return wasmInitPromise
  wasmInitPromise = (async () => {
    const base = document.documentElement.dataset.engine || '/static/engine/'
    wasmWorker = new Worker(base + 'worker.js')
    // The worker posts 'ready' only after the engine's Module.engine_ready
    // is set (not only onRuntimeInitialized).
    const readyPromise = new Promise((resolve, reject) => {
      let settled = false
      const cleanup = () => {
        wasmWorker.removeEventListener('message', onMsg)
        clearTimeout(timeoutId)
      }
      const onMsg = (e) => {
        const d = e.data || {}
        if (settled) return
        if (d.type === 'ready') { settled = true; cleanup(); resolve() }
        else if (d.type === 'error') { settled = true; cleanup(); reject(new Error(d.error)) }
      }
      // Timeout: the engine must report ready within 30 s.
      const timeoutId = setTimeout(() => {
        if (!settled) { settled = true; cleanup(); reject(new Error('Máy cờ WASM chưa khởi động.')) }
      }, 30000)
      wasmWorker.addEventListener('message', onMsg)
    })
    wasmWorker.postMessage({ type: 'init', base })
    await readyPromise
    wasmReady = true
  })()
  return wasmInitPromise
}

function wasmMove(fen, movetime) {
  return new Promise((resolve, reject) => {
    let settled = false
    const cleanup = () => {
      wasmWorker.removeEventListener('message', onMsg)
      clearTimeout(timeoutId)
    }
    const onMsg = (e) => {
      const d = e.data || {}
      if (d.type === 'line') {
        const m = String(d.line).match(/^bestmove\s+(\S+)/)
        // Resolve only after the bestmove line arrives.
        if (m && !settled) { settled = true; cleanup(); resolve(m[1]) }
      } else if (d.type === 'error') {
        if (!settled) { settled = true; cleanup(); reject(new Error(d.error)) }
      }
    }
    // Timeout safety: no bestmove within movetime + 10 s.
    const timeoutId = setTimeout(() => {
      if (!settled) { settled = true; cleanup(); reject(new Error('Máy chưa trả lời.')) }
    }, movetime + 10000)
    wasmWorker.addEventListener('message', onMsg)
    wasmWorker.postMessage({ type: 'command', command: 'uci' })
    wasmWorker.postMessage({ type: 'command', command: 'isready' })
    wasmWorker.postMessage({ type: 'command', command: 'position fen ' + fen })
    wasmWorker.postMessage({ type: 'command', command: 'go movetime ' + movetime })
  })
}

// ---------- Máy ----------
async function engineTurn() {
  const state = stateAt(session.cursor)
  if ((session.kind !== 'game' && session.kind !== 'puzzle') || thinking || !anyLegalMove(state)) return
  const requestId = ++engineTurnId
  const gameId = session.id
  const cursor = session.cursor
  const position = fenOf(state)
  const stillCurrent = () =>
    (session.kind === 'game' || session.kind === 'puzzle') &&
    session.id === gameId &&
    session.cursor === cursor &&
    fenOf(stateAt(session.cursor)) === position
  if (engineAbort) engineAbort.abort()
  const controller = new AbortController()
  engineAbort = controller
  thinking = true
  engineError = ''
  render()
  try {
    let moveText = ''
    if (backendOk) {
      const result = await api('xiangqi/move', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ fen: position, movetime: level }),
        signal: controller.signal,
      })
      moveText = result.move || ''
    } else {
      await initWasmEngine()
      moveText = await wasmMove(position, level)
    }
    // Phản hồi của lượt cũ: bỏ qua, không đụng vào trạng thái hiện tại.
    if (requestId !== engineTurnId || controller.signal.aborted) return
    if (!stillCurrent()) return
    const parts = String(moveText).match(/^([a-i]\d{1,2})([a-i]\d{1,2})$/)
    if (!parts) throw Error('Máy trả về nước đi không hợp lệ.')
    const from = engineIndex(parts[1])
    const to = engineIndex(parts[2])
    if (!legalMoves(state, from).includes(to)) throw Error('Máy trả về nước đi trái luật.')
    if (session.cursor < session.moves.length) session.moves.length = session.cursor
    session.moves.push({ from, to })
    session.cursor = session.moves.length
    save()
  } catch (error) {
    if (requestId !== engineTurnId || controller.signal.aborted) return
    engineError = error.name === 'AbortError' ? '' : error.message || 'Máy chưa trả lời. Hãy đi lại nước cuối để thử lại.'
  } finally {
    // Chỉ lượt hiện tại mới được mở khóa bàn cờ.
    if (requestId === engineTurnId) {
      thinking = false
      if (engineAbort === controller) engineAbort = null
      render()
    }
  }
}

// ---------- Lưu ván ----------
function save(reply = false) {
  const puzzle = session.kind === 'puzzle'
  if ((!puzzle && session.kind !== 'game') || (puzzle && !session.puzzleEdited)) return
  const puzzleDate = puzzle ? puzzles[session.puzzle]?.date : null
  const id = session.id || (puzzleDate ? 'puzzle-' + puzzleDate : null)
  if (!id) return
  session.id = id
  const payload = {
    id,
    reply,
    name: session.name,
    kind: puzzle ? 'puzzle' : 'game',
    puzzle: puzzleDate,
    fen: puzzle ? fenOf(parseFen(session.start)) : session.start,
    moves: session.moves.map((move) => [move.from, move.to]),
    cursor: session.cursor,
  }
  if (!backendOk) {
    const games = stored('xq-games', {})
    games[id] = { ...payload, updated: Date.now() / 1000 }
    if (!store('xq-games', games)) $('#xq-status').textContent = 'Chưa lưu được ván trên thiết bị này.'
    loadSaved()
    return
  }
  pendingSave = pendingSave.then(async () => {
    try {
      await api('games', {
        method: 'POST',
        keepalive: true,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      await loadSaved()
    } catch (error) {
      if (session.id === id) {
        engineError = 'Chưa lưu được ván cờ: ' + error.message
        $('#xq-undo').title = engineError
      }
    }
  })
}

async function loadSaved() {
  try {
    let games = []
    if (backendOk) {
      games = await api('games')
    } else {
      games = Object.values(stored('xq-games', {}))
    }
    saved = games.filter((game) => game.kind !== 'puzzle').sort((a, b) => b.updated - a.updated)
    puzzleProgress = new Map(games.filter((game) => game.kind === 'puzzle').map((game) => [game.puzzle, game]))
  } catch {
    saved = []
    puzzleProgress = new Map()
  }
  renderLists()
  markActive()
}

async function removeGame(id) {
  try {
    if (backendOk) {
      await pendingSave
      await api('games/' + encodeURIComponent(id), { method: 'DELETE' })
    } else {
      const all = stored('xq-games', {})
      delete all[id]
      store('xq-games', all)
    }
    if (session.id === id && session.kind === 'puzzle') {
      puzzleProgress.delete(puzzles[session.puzzle].date)
      session.puzzleEdited = false
      session.id = null
      openPuzzle(session.puzzle)
    } else if (session.id === id) {
      cancelEngine()
      session.id = null
      openPuzzle(0)
    }
  } catch (error) {
    engineError = 'Chưa xóa được: ' + error.message
    $('#xq-undo').title = engineError
  }
  await loadSaved()
}

// ---------- Mở ván ----------
function openPuzzle(index, cursor) {
  const puzzle = puzzles[index]
  if (!puzzle) return
  cancelEngine()
  stopPlaying()
  const progress = puzzleProgress.get(puzzle.date)
  const savedMoves = (progress?.moves || []).map(([from, to]) => ({ from, to }))
  const resume = progress && validLine(puzzle.fen, savedMoves, progress.cursor)
  Object.assign(session, {
    kind: 'puzzle',
    id: resume ? progress.id : null,
    puzzle: index,
    name: 'Cờ thế · ' + puzzle.date.slice(8) + '/' + puzzle.date.slice(5, 7),
    start: puzzle.fen,
    moves: resume ? savedMoves : puzzle.moves.map(([from, to]) => ({ from: squareIndex(from), to: squareIndex(to) })),
    cursor: resume ? progress.cursor : 0,
    selected: null,
    puzzleEdited: Boolean(resume),
  })
  if (Number.isInteger(cursor) && cursor >= 0 && cursor <= session.moves.length) session.cursor = cursor
  render()
  markActive()
  if (resume && progress.reply && session.cursor === session.moves.length) engineTurn()
}

function validLine(fen, moves, cursor) {
  if (!Array.isArray(moves) || !Number.isInteger(cursor) || cursor < 0 || cursor > moves.length) return false
  let state
  try {
    state = parseFen(fen)
  } catch {
    return false
  }
  if (state.board.length !== 90 || !state.board.includes('K') || !state.board.includes('k')) return false
  for (const move of moves) {
    if (!Number.isInteger(move.from) || !Number.isInteger(move.to) || move.from < 0 || move.to < 0 || move.from >= 90 || move.to >= 90) return false
    if (!legalMoves(state, move.from).includes(move.to)) return false
    state = applyMove(state, move.from, move.to)
  }
  return true
}

function openGame(game) {
  cancelEngine()
  stopPlaying()
  const moves = (game.moves || []).map(([from, to]) => ({ from, to }))
  const cursor = game.cursor ?? moves.length
  if (!validLine(game.fen, moves, cursor)) {
    engineError = 'Biên bản ván này không hợp lệ. Có thể xóa ván rồi tạo lại.'
    render()
    return
  }
  Object.assign(session, {
    kind: 'game',
    id: game.id,
    name: game.name,
    start: game.fen,
    moves,
    cursor,
    selected: null,
    puzzleEdited: false,
  })
  render()
  markActive()
  maybeEngineMove()
}

function newGame() {
  cancelEngine()
  stopPlaying()
  const now = new Date()
  const two = (value) => String(value).padStart(2, '0')
  const stamp = two(now.getDate()) + '/' + two(now.getMonth() + 1) + ' ' + two(now.getHours()) + ':' + two(now.getMinutes())
  Object.assign(session, {
    kind: 'game',
    id: crypto.randomUUID(),
    name: 'Ván ' + stamp,
    start: START_FEN,
    moves: [],
    cursor: 0,
    selected: null,
    puzzleEdited: false,
  })
  render()
  save()
  markActive()
}

// ---------- Nối sự kiện ----------
let wired = false

function wire() {
  if (wired) return
  wired = true
  buildBoard()

  boardEl().addEventListener('click', (event) => {
    const square = event.target.closest('.xq-sq')
    if (!square) return
    const index = Number(square.dataset.i)
    const state = stateAt(session.cursor)
    if (session.selected !== null) {
      if (index === session.selected) {
        session.selected = null
        return render()
      }
      if (play(session.selected, index)) return
    }
    const piece = state.board[index]
    session.selected = piece && isRed(piece) === (state.side === 'r') ? index : null
    if (session.selected !== null) stopPlaying()
    render()
  })

  $('#xq-first').onclick = () => {
    stopPlaying()
    cancelEngine()
    session.cursor = 0
    session.selected = null
    render()
  }
  $('#xq-prev').onclick = () => {
    stopPlaying()
    step(-1)
  }
  $('#xq-next').onclick = () => {
    stopPlaying()
    step(1)
  }
  $('#xq-last').onclick = () => {
    stopPlaying()
    cancelEngine()
    session.cursor = session.moves.length
    session.selected = null
    render()
    maybeEngineMove()
  }
  $('#xq-play').onclick = togglePlay
  $('#xq-new').onclick = newGame
  $('#xq-undo').onclick = () => {
    stopPlaying()
    if (!session.cursor) return
    if (session.kind === 'puzzle' && !session.puzzleEdited) return step(-1)
    const back = session.kind === 'game' && session.moves.length === session.cursor ? 2 : 1
    session.moves.length = Math.max(session.cursor - back, 0)
    session.cursor = session.moves.length
    session.selected = null
    render()
    save()
  }
  $('#xq-level').onchange = (event) => {
    level = Number(event.target.value)
    store('xq-level', level)
  }
}

window.addEventListener('sync-data', async ({ detail }) => {
  if (!detail.includes('xq-games') || !puzzles.length) return
  await loadSaved()
  if (thinking || playing || session.selected !== null || !session.id) return
  const game = stored('xq-games', {})[session.id]
  if (!game || game.moves.length === session.moves.length && game.cursor === session.cursor) return
  if (game.kind === 'puzzle') openPuzzle(session.puzzle)
  else openGame(game)
})

export async function showXiangqi() {
  wire()
  const first = !puzzles.length
  if (first) {
    try {
      const response = await fetch('/static/puzzles.json')
      const data = await response.json()
      puzzles = Object.entries(data)
        .map(([date, puzzle]) => ({ date, fen: puzzle.fen, moves: puzzle.moves }))
        .sort((a, b) => b.date.localeCompare(a.date))
    } catch {
      puzzles = []
    }
  }
  // Kiểm tra máy chủ; nếu không có thì dùng engine WASM + lưu trong trình duyệt.
  if (!staticSite) {
    try {
      const probe = await fetch('/api/progress')
      backendOk = probe.ok
    } catch {
      backendOk = false
    }
  }
  await loadSaved()
  if (first && !session.name) {
    const last = stored('xq-active', {})
    const game = saved.find((item) => item.id === last.id) || (!last.date && saved[0])
    const index = puzzles.findIndex((item) => item.date === last.date)
    if (game) openGame({ ...game, cursor: Math.min(game.id === last.id ? last.cursor ?? game.cursor : game.cursor, game.moves.length) })
    else if (puzzles.length) openPuzzle(index < 0 ? 0 : index, index < 0 ? undefined : last.cursor)
  }
  if (!backendOk) {
    try { await initWasmEngine() } catch (e) { engineError = 'Chưa tải được máy cờ: ' + e.message }
  }
  render()
}

export function initXiangqi() {
  wire()
  $('#xq-first').replaceChildren(icon('skip-back'))
  $('#xq-prev').replaceChildren(icon('chevron-left'))
  updatePlayButton()
  $('#xq-next').replaceChildren(icon('chevron-right'))
  $('#xq-last').replaceChildren(icon('skip-forward'))
  $('#xq-level').replaceChildren(
    ...Object.entries(LEVELS).map(([value, label]) => {
      const option = el('option', '', label)
      option.value = value
      if (Number(value) === level) option.selected = true
      return option
    }),
  )
}
