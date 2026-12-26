import { readFileSync, writeFileSync, mkdirSync, copyFileSync } from 'node:fs'
import postcss from 'postcss'
import parse from 'postcss-value-parser'

const read = (path) => readFileSync(path, 'utf8')
const tokens = JSON.parse(read('tokens.json'))
const resolve = (token, path = []) => {
  if (!token || path.includes(token)) throw Error('Unknown or circular token')
  const key = token.$value.match(/^\{ref\.(.+)\}$/)?.[1]
  return key ? resolve(tokens.ref[key], [...path, token]) : token.$value
}
const project = (group) => Object.fromEntries(Object.entries(group).map(([name, t]) => [name, resolve(t)]))
const light = project(tokens.ui)
const fixedPixels = /\dpx\b/i
for (const [key, value] of Object.entries(light)) {
  if (fixedPixels.test(value)) throw Error('Use relative units for ' + key)
}
const block = (group) =>
  Object.entries(group)
    .map(([key, value]) => '  --' + key + ': ' + value + ';')
    .join('\n')
const out = (name, data) => {
  if (process.argv.includes('--check')) {
    if (read(name) !== data) throw Error('Build drift: ' + name)
  } else writeFileSync(name, data)
}

// Keep the same five type sizes across components and breakpoints.
const roles = ['title', 'section', 'subheading', 'copy', 'timing']
const sizes = roles.map((role) => light['font-' + role])
if (sizes.some((v, i) => !/^\d+(?:\.\d+)?rem$/.test(v) || (i > 0 && parseFloat(v) >= parseFloat(sizes[i - 1]))))
  throw Error('The five type sizes must be distinct and descending in rem')
const sheets = ['layout.css', 'static/xiangqi.css', 'typography.css']
const css = postcss.root()
for (const file of sheets) {
  const source = read(file)
  if (fixedPixels.test(source)) throw Error('Use relative units in ' + file)
  const sheet = postcss.parse(source, { from: file })
  sheet.walkDecls((d) => {
    if (/^(padding(?:-|$)|border(?:-[a-z]+)*-radius$)/.test(d.prop) && !/^var\(--[\w-]+\)$/.test(d.value))
      throw d.error('Use one shared padding or radius variable from tokens.json')
    if (d.prop === 'font' && d.value !== 'inherit') throw d.error('Use the typography roles instead of font shorthand')
    if (d.prop !== 'font-size') return
    const rootScale = d.parent.selector === 'html' && d.value === 'var(--scale-root)'
    if (file !== 'typography.css' || d.parent.parent !== sheet ||
        !(rootScale || roles.some((role) => d.value === 'var(--font-' + role + ')')))
      throw d.error('Define sizes only in typography.css using the five shared roles')
  })
  css.append(sheet)
}
css.walkDecls((d) =>
  parse(d.value).walk((node) => {
    const v = node.value
    if (node.type === 'function' && v === 'url') return false
    if (node.type === 'word' && v.startsWith('--') && !(v.slice(2) in light))
      throw d.error('Unknown token ' + v)
    if (/^#|^-?[\d.]+(r?em|px|d?vh|d?vw|ms|s)$|^(rgb|hsl|oklch)a?$/.test(v))
      throw d.error('Put ' + v + ' in tokens.json')
  }),
)
css.walkAtRules('media', (rule) => {
  rule.params = rule.params.replace(
    /\$(\w+)/g,
    (_, key) =>
      light['screen-' + key] ||
      (() => {
        throw Error(key)
      })(),
  )
})
out('tokens.manifest.json', JSON.stringify(light, null, 2))
out('static/tokens.css', '/* Generated from tokens.json */\n:root {\n' + block(light) + '\n}\n')
out('static/style.css', '/* Edit layout.css, static/xiangqi.css or typography.css, then run npm run build */\n' + css.toString())
mkdirSync('static/fonts', { recursive: true })
let fonts = ''
for (const [face, weights] of Object.entries({ 'google-sans': [400, 500, 600, 700] })) {
  const pkg = 'node_modules/@fontsource/' + face
  copyFileSync(pkg + '/LICENSE', 'static/fonts/' + face + '.txt')
  for (const weight of weights) {
    for (const chunk of read(pkg + '/' + weight + '.css').split('/* ')) {
      if (
        !['latin', 'latin-ext', 'vietnamese'].some((lang) =>
          chunk.startsWith(face + '-' + lang + '-' + weight + '-normal'),
        )
      )
        continue
      const file = chunk.match(/files\/(.+?woff2)/)[1]
      copyFileSync(pkg + '/files/' + file, 'static/fonts/' + file)
      fonts += '/* ' + chunk.replace(/, url.+?woff'\)/, '').replace('./files/', './fonts/')
    }
  }
}
out('static/fonts.css', fonts)
const icons =
  'settings list-music circle-play book-open minus plus skip-back skip-forward audio-lines music-2 external-link library pin folder-open folder chevron-right chevron-down chevron-up chevron-left search arrow-left bookmark bookmark-check book-marked book-plus check x refresh-cw image type link-2 cloud-alert list-video monitor-play play pause chess-pawn puzzle menu files download upload sparkles trophy trash-2 newspaper cloud-sun dollar-sign users message-circle mail globe tv volume-2 minimize-2 maximize-2 a-arrow-down a-arrow-up arrow-up-right shirt droplets wind umbrella thermometer leaf pencil'.split(
    ' ',
  )
copyFileSync('node_modules/lucide-static/LICENSE', 'static/icons-license.txt')
out(
  'static/icons.svg',
  '<svg xmlns="http://www.w3.org/2000/svg">' +
    icons
      .map((name) => {
        const svg = read('node_modules/lucide-static/icons/' + name + '.svg')
        return (
          '<symbol id="' +
          name +
          '" viewBox="0 0 24 24">' +
          svg.split('>\n').slice(2).join('>\n').split('</svg>')[0] +
          '</symbol>'
        )
      })
      .join('\n') +
    '</svg>',
)
const mark =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><circle cx="32" cy="32" r="30" fill="' +
  light['color-logo'] +
  '"/><circle cx="32" cy="22" r="11" fill="' +
  light['color-sun'] +
  '"/><path fill="' +
  light['color-white'] +
  '" d="M8 30q13-2 23 7v17Q21 45 11 45Zm48 0Q43 28 33 37v17q10-9 20-9Z"/><path d="M14 25q9 0 18 9 9-9 18-9" stroke="' +
  light['color-white'] +
  '" fill="none" stroke-width="2.5" stroke-linecap="round"/></svg>'
out('static/mark.svg', mark)
