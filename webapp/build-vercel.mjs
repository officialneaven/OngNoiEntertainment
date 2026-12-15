import { cpSync, readFileSync, writeFileSync } from 'node:fs'

// The family API and its private configuration stay on the local server.
cpSync('static', 'dist/static', { recursive: true, filter: (path) => !path.endsWith('index.html') })
const html = readFileSync('static/index.html', 'utf8')
writeFileSync('dist/index.html', html.replace('<html lang="vi">', '<html lang="vi" data-static>'))
