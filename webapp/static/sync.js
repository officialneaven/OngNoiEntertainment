// Only paired browsers exchange progress. Keep a local copy for offline changes.
const tables = ['progress', 'watching', 'shelf', 'xq-games']
const read = (key, fallback) => JSON.parse(localStorage.getItem(key)) ?? fallback
const write = (key, data) => localStorage.setItem(key, JSON.stringify(data))
const status = document.querySelector('#sync-status')
const panel = document.querySelector('#device-sync')
let device, timer, busy = false, lastRead = 0

async function request(body, keepalive = false) {
  const response = await fetch('/api/sync', {
    method: body ? 'POST' : 'GET',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: body && JSON.stringify(body),
    keepalive,
    signal: AbortSignal.timeout(15000),
  })
  if (!response.ok) throw Error(response.status === 401
    ? 'Hãy mở lại liên kết ghép thiết bị.'
    : 'Drive chưa phản hồi.')
  return response.json()
}

function rows(table, value) {
  if (!value) return {}
  return table === 'shelf' ? Object.fromEntries(value.map((file) => [file.id, file])) : value
}

export function track(table, before, after) {
  if (!device || !tables.includes(table)) return
  const old = rows(table, before)
  const current = rows(table, after)
  const pending = read('sync-pending', {})
  const stamps = read('sync-stamps', {})
  for (const id of new Set([...Object.keys(old), ...Object.keys(current)])) {
    const value = current[id]
    if (JSON.stringify(old[id]) === JSON.stringify(value)) continue
    const key = table + '/' + id
    const time = table === 'shelf' || !value ? Date.now() / 1000 : value.updated
    const updated = Math.max(time, (stamps[key] || 0) + 0.001)
    stamps[key] = updated
    pending[key] = value ? { ...value, updated } : { deleted: true, updated }
  }
  write('sync-stamps', stamps)
  write('sync-pending', pending)
  if (!timer) timer = setTimeout(() => sync(false), 3000)
}

function merge(remote, seed) {
  const stamps = read('sync-stamps', {})
  const pending = read('sync-pending', {})
  const changed = []
  for (const table of tables) {
    const local = rows(table, read(table, null))
    let dirty = false
    if (seed) {
      for (const [id, value] of Object.entries(local)) {
        const key = table + '/' + id
        const updated = stamps[key] || value.updated || 1
        if (!remote[key] || updated > remote[key].updated) pending[key] = { ...value, updated }
        stamps[key] = updated
      }
    }
    for (const [key, item] of Object.entries(remote)) {
      if (!key.startsWith(table + '/')) continue
      const id = key.slice(table.length + 1)
      if (item.updated <= (stamps[key] || local[id]?.updated || 0)) continue
      stamps[key] = item.updated
      delete pending[key]
      if (item.deleted) delete local[id]
      else local[id] = item
      dirty = true
    }
    if (dirty) {
      write(table, table === 'shelf' ? Object.values(local) : local)
      if (table === 'xq-games') {
        const newest = Object.values(local).sort((a, b) => b.updated - a.updated)[0]
        if (newest) write('xq-active', { id: newest.id, date: newest.puzzle, cursor: newest.cursor })
      }
      changed.push(table)
    }
  }
  write('sync-stamps', stamps)
  write('sync-pending', pending)
  if (changed.length) window.dispatchEvent(new CustomEvent('sync-data', { detail: changed }))
}

async function sync(pull = true) {
  clearTimeout(timer)
  timer = null
  if (busy || !device) return
  busy = true
  try {
    status.textContent = 'Đang đồng bộ…'
    if (pull) {
      merge(await request(), !read('sync-seeded', false))
      write('sync-seeded', true)
      lastRead = Date.now()
    }
    const changes = read('sync-pending', {})
    if (Object.keys(changes).length) {
      await request({ device, changes }, document.hidden && JSON.stringify(changes).length < 16000)
      const pending = read('sync-pending', {})
      for (const [key, sent] of Object.entries(changes)) {
        if (pending[key]?.updated === sent.updated) delete pending[key]
      }
      write('sync-pending', pending)
      if (Object.keys(pending).length) timer = setTimeout(() => sync(false), 3000)
    }
    status.textContent = 'Đã đồng bộ lúc ' + new Date().toLocaleTimeString('vi-VN')
  } catch (error) {
    status.textContent = 'Đang lưu trên máy này. ' + error.message
  } finally {
    busy = false
  }
}

export async function startSync() {
  const pair = location.hash.match(/^#pair=([\w=-]{60,2000})$/)?.[1]
  if (pair) history.replaceState(null, '', location.pathname)
  if (!pair && !read('sync-device', null)) return
  panel.hidden = false
  if (pair) {
    try {
      await request({ pair })
      if (!read('sync-device', null)) write('sync-device', crypto.randomUUID())
      write('sync-seeded', false)
    } catch (error) {
      status.textContent = 'Chưa ghép được. ' + error.message
      document.querySelector('#settings-dialog').showModal()
      return
    }
  }
  device = read('sync-device', null)
  document.querySelector('#sync-now').onclick = () => sync()
  document.querySelector('#unpair').onclick = async () => {
    try {
      await request({ disconnect: true })
      for (const key of ['sync-device', 'sync-seeded', 'sync-pending', 'sync-stamps']) localStorage.removeItem(key)
      location.reload()
    } catch {
      status.textContent = 'Chưa ngắt được kết nối. Hãy thử lại.'
    }
  }
  window.addEventListener('online', () => sync())
  window.addEventListener('pagehide', () => sync(false))
  document.addEventListener('visibilitychange', () => sync(!document.hidden))
  setInterval(() => {
    if (!document.hidden && Date.now() - lastRead > 25000) sync()
  }, 30000)
  await Promise.race([sync(), new Promise((resolve) => setTimeout(resolve, 2200))])
  if (pair) document.querySelector('#settings-dialog').showModal()
}
