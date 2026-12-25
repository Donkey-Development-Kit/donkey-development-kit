import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { readFile, readdir } from 'node:fs/promises'
import { dirname, join, resolve } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

import {
  TAGS,
  formatDuration,
  galleryMarkdown,
  mediaOf,
  validateManifest,
  validateVideoMap,
  watchIds,
  watchMarkdown,
} from './videos.mjs'
import { pageStatus } from './video-status.mjs'

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const CONTENT = join(ROOT, 'content')
const MAP = JSON.parse(await readFile(join(ROOT, 'data', 'videos.json'), 'utf8'))
const MANIFEST = JSON.parse(await readFile(join(ROOT, 'public', 'videos.json'), 'utf8')).videos

// A docs route resolves to content/<route>.mdx or content/<route>/index.mdx.
function pageExists(route) {
  const rel = route.replace(/^\//, '')
  return existsSync(join(CONTENT, `${rel}.mdx`)) || existsSync(join(CONTENT, rel, 'index.mdx'))
}

async function mdxFiles(dir = CONTENT) {
  const out = []
  for (const e of await readdir(dir, { withFileTypes: true })) {
    const p = join(dir, e.name)
    if (e.isDirectory()) out.push(...(await mdxFiles(p)))
    else if (e.name.endsWith('.mdx')) out.push(p)
  }
  return out
}

test('the video map is well formed and every page exists', () => {
  assert.deepEqual(validateVideoMap(MAP, pageExists), [])
})

test('the validator rejects a bad entry', () => {
  const bad = { 'Not Kebab': { title: 'x', module: 'm', tag: 'Movie', page: 'nope', issue: 1 } }
  const problems = validateVideoMap(bad, () => false)
  assert.ok(problems.some(p => /kebab-case/.test(p)))
  assert.ok(problems.some(p => /tag must be one of/.test(p)))
  assert.ok(problems.some(p => /root-relative/.test(p)))
  assert.equal(TAGS.length, 3)
})

test('every published video is in the map, with a usable base URL', () => {
  assert.deepEqual(validateManifest(MANIFEST, MAP), [])
})

test('the manifest validator rejects an unknown id, a bad base and a bad duration', () => {
  const problems = validateManifest({ ghost: { base: 'http://x/v', dur: 0 } }, MAP)
  assert.ok(problems.some(p => /not in data\/videos\.json/.test(p)))
  assert.ok(problems.some(p => /base must be an https URL/.test(p)))
  assert.ok(problems.some(p => /dur must be/.test(p)))
})

test('the validators check symbols in the map and rev in the manifest', () => {
  const entry = { title: 'x', module: 'm', tag: 'Feature', page: '/p', issue: 1 }
  const ok = { v: { ...entry, symbols: { 'core/errors.py': ['classify'] } } }
  assert.deepEqual(validateVideoMap(ok, () => true), [])
  for (const symbols of [[], {}, { f: [] }, { f: [''] }, { f: 'classify' }]) {
    const problems = validateVideoMap({ v: { ...entry, symbols } }, () => true)
    assert.ok(problems.some(p => /symbols must map a file/.test(p)), JSON.stringify(symbols))
  }
  const map = { v: entry }
  const published = { base: 'https://h.example/v/', dur: 3 }
  assert.deepEqual(validateManifest({ v: { ...published, rev: 'a1b2c3d4e5f6' } }, map), [])
  assert.ok(validateManifest({ v: { ...published, rev: '' } }, map).some(p => /rev must be/.test(p)))
})

test('mediaOf joins a published video and leaves an unpublished one coming', () => {
  const manifest = { 'ddk-quickstart': { base: 'https://h.example/v/', dur: 12.4 } }
  assert.deepEqual(mediaOf('ddk-quickstart', manifest), {
    url: 'https://h.example/v/ddk-quickstart.mp4',
    poster: 'https://h.example/v/ddk-quickstart.png',
    duration: 12,
  })
  assert.equal(mediaOf('ddk-tutorial-support-triage', manifest), null)
})

test('every <Watch id> in the docs is in the video map', async () => {
  const missing = []
  for (const file of await mdxFiles()) {
    for (const id of watchIds(await readFile(file, 'utf8'))) {
      if (!(id in MAP)) missing.push(`${file.slice(ROOT.length + 1)}: ${id}`)
    }
  }
  assert.deepEqual(missing, [])
})

test('watchIds finds embeds with the id attribute', () => {
  assert.deepEqual(watchIds('<Watch id="a-b"/> text <Watch id="c"/>'), ['a-b', 'c'])
})

test('every video relates to a page with a valid status', () => {
  for (const [id, v] of Object.entries(MAP)) {
    const { label, tone } = pageStatus(v.page)
    assert.ok(['Live', 'Offline-verified', 'Roadmap'].includes(label), `${id}: ${label}`)
    assert.ok(['live', 'neutral', 'roadmap'].includes(tone), `${id}: ${tone}`)
  }
})

test('pageStatus reads the page frontmatter', () => {
  assert.equal(pageStatus('/quickstart').label, 'Live')
  assert.equal(pageStatus('/scenarios/support-triage').label, 'Offline-verified')
  assert.throws(() => pageStatus('/no-such-page'), /has no content file/)
})

test('every page that embeds a Watch is a page the map names', async () => {
  const pages = new Set(Object.values(MAP).map(v => v.page))
  for (const file of await mdxFiles()) {
    const src = await readFile(file, 'utf8')
    if (watchIds(src).length === 0) continue
    const route = '/' + file.slice(CONTENT.length + 1).replace(/(\/index)?\.mdx$/, '')
    // the home page is content/index.mdx: its route is '/', not '/index'
    if (route === '/index') { assert.ok(pages.has('/'), '/ embeds a video but no map entry points at it'); continue }
    if (route === '/video-gallery') continue
    assert.ok(pages.has(route), `${route} embeds a video but no map entry points at it`)
  }
})

test('formatDuration writes m:ss, or Coming soon when unpublished', () => {
  assert.equal(formatDuration(65), '1:05')
  assert.equal(formatDuration(600), '10:00')
  assert.equal(formatDuration(null), 'Coming soon')
})

test('the markdown export names each video, linked once published', () => {
  const map = {
    a: { title: 'A', module: 'M1', tag: 'Feature', page: '/a', issue: 1 },
    b: { title: 'B', module: 'M2', tag: 'Tutorial', page: '/b', issue: 2 },
  }
  const manifest = { a: { base: 'https://x.github.io/r/v/', dur: 125.4 } }
  assert.equal(watchMarkdown('a', map, manifest), 'Video: [A](https://x.github.io/r/v/a.mp4) (2:05)')
  assert.equal(watchMarkdown('b', map, manifest), 'Video (coming soon): B')
  assert.throws(() => watchMarkdown('nope', map, manifest), /no entry/)
  assert.equal(
    galleryMarkdown(map, manifest),
    '## M1\n\n- [A](https://x.github.io/r/v/a.mp4): Feature, 2:05. Related docs: [/a](/a)\n\n' +
      '## M2\n\n- B: Tutorial, Coming soon. Related docs: [/b](/b)',
  )
})
