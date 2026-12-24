import { cpSync, readFileSync, writeFileSync, readdirSync, existsSync } from 'node:fs'
import { basename } from 'node:path'
import { createHash } from 'node:crypto'

// Only public assets enter dist. Change the engine URL whenever its bytes change.
cpSync('static', 'dist/static', { recursive: true, filter: (path) => !['index.html', 'engine'].includes(basename(path)) })
const hash = createHash('sha256')
for (const file of readdirSync('static/engine').sort()) hash.update(file).update(readFileSync('static/engine/' + file))
const engine = '/static/engine/' + hash.digest('hex').slice(0, 16) + '/'
cpSync('static/engine', 'dist' + engine, { recursive: true })
const html = readFileSync('static/index.html', 'utf8')
writeFileSync('dist/index.html', html.replace('<html lang="vi">', `<html lang="vi" data-static data-engine="${engine}">`))
if (existsSync('static/privacy.html')) cpSync('static/privacy.html', 'dist/privacy.html')
