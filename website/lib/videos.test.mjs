import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { readFile, readdir } from 'node:fs/promises'
import { dirname, join, resolve } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

import { TAGS, mediaOf, validateManifest, validateVideoMap, watchIds } from './videos.mjs'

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
