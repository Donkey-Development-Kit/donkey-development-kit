// The status of the docs page a video relates to (#2026): the page's frontmatter
// `status`, read at build time. Server-only: it reads content/ from disk, so it
// is called from server components and tests, never from a client component.
import { existsSync, readFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { statusOf } from './status.mjs'

const CONTENT = resolve(dirname(fileURLToPath(import.meta.url)), '..', 'content')

/** The content file behind a root-relative docs route, or null. */
export function contentFileFor(route) {
  const rel = route.replace(/^\//, '')
  for (const candidate of [join(CONTENT, `${rel}.mdx`), join(CONTENT, rel, 'index.mdx')]) {
    if (existsSync(candidate)) return candidate
  }
  return null
}

/** The frontmatter `status` of the page at `route`, as {label, tone, summary}. */
export function pageStatus(route) {
  const file = contentFileFor(route)
  if (!file) throw new Error(`video page ${route} has no content file`)
  const m = readFileSync(file, 'utf8').match(/^---\n([\s\S]*?)\n---\n/)
  const line = (m ? m[1] : '').split('\n').find(l => /^status:/.test(l))
  const status = line ? line.replace(/^status:\s*/, '').trim() : undefined
  const { label, tone, summary } = statusOf({ status }, route)
  return { label, tone, summary }
}
