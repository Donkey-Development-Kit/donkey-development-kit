// Generate the AI-readable docs artifacts from the Nextra pages (#205, BG §1.10):
//
//   public/llms.txt        — llmstxt.org index: sectioned list of links to the .md pages
//   public/llms-full.txt   — every page's markdown inlined into one file
//   public/<path>.md        — raw markdown for each page, served beside its .html
//
// Source of truth is the pages themselves: ordering + titles come from the
// `_meta.js` tree, content + description from each `.mdx` and its frontmatter.
// The frontmatter `status:` (lib/status.mjs, #797) is shown in each llms.txt
// entry and under the H1 of each per-page .md, as the rendered badge is on the
// site (and, like the badge, left out for `statusBadge: false` pages); a page
// with a missing or unknown status fails the run.
// This script owns NO copy of the content — it only transforms what already
// ships on the site, so it can never invent an endpoint/header/class name the
// pages don't already document (verification discipline). CI regenerates and fails on any diff
// (see .github/workflows/ci.yml), so the committed artifacts cannot drift.
//
// Run: `npm run generate:llms` (also runs automatically via `prebuild`).

import { readFile, writeFile, mkdir, access, rm, readdir } from 'node:fs/promises'
import { dirname, join, resolve, relative, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

import { statusOf } from '../lib/status.mjs'
import { galleryMarkdown, watchMarkdown } from '../lib/videos.mjs'

const HERE = dirname(fileURLToPath(import.meta.url))
const WEBSITE = resolve(HERE, '..')
const CONTENT = join(WEBSITE, 'content')
const PUBLIC = join(WEBSITE, 'public')
// The video map and the publish manifest (#2026, #2027): <Watch> and
// <VideoGallery> are rendered as markdown from them, not dropped like other
// components, so a reader of the .md knows the video exists.
const VIDEO_MAP = JSON.parse(await readFile(join(WEBSITE, 'data', 'videos.json'), 'utf8'))
const VIDEO_MANIFEST = JSON.parse(await readFile(join(PUBLIC, 'videos.json'), 'utf8')).videos
// Per-page .md files this script wrote last time. Tracked in git so a moved or
// removed page's stale .md shows up as a deletion in the PR that moves it.
const MANIFEST = join(HERE, 'llms-manifest.json')

// The deployed site URL. GitHub Pages serves it from the root of the
// docs.donkey-kit.dev custom domain (#909), so /llms.txt sits at the domain root.
const SITE = 'https://docs.donkey-kit.dev'

const TITLE = 'Donkey Development Kit'
const TAGLINE =
  'An SDK for consuming Agent Fabric governance from Python agent code, without adopting Mule.'

async function exists(p) {
  try {
    await access(p)
    return true
  } catch {
    return false
  }
}

// --- _meta.js reading -------------------------------------------------------
// The _meta.js files are `export default { ... }` object literals (string
// titles + `{type:'separator'}` markers). The website package is CommonJS, so
// a plain `import()` of the ESM-syntax .js would fail — importing the source as
// a data: URL module always evaluates it as ESM, which is what Nextra assumes.
async function readMeta(dir) {
  const metaPath = join(dir, '_meta.js')
  if (!(await exists(metaPath))) return null
  const src = await readFile(metaPath, 'utf8')
  const mod = await import(`data:text/javascript,${encodeURIComponent(src)}`)
  return mod.default
}

// --- page collection --------------------------------------------------------
// Walk the _meta.js tree into an ordered, flat page list. Each page records the
// section it belongs under (a top-level separator title, or the label of the
// sub-directory it lives in) for grouping in llms.txt.
async function collectPages(dir, urlPrefix, section, pages) {
  const meta = await readMeta(dir)
  if (!meta) return
  let currentSection = section
  for (const [key, value] of Object.entries(meta)) {
    if (value && typeof value === 'object' && value.type === 'separator') {
      currentSection = value.title || currentSection
      continue
    }
    // `display: 'hidden'` entries are routable but not in the site's navigation.
    // They keep their per-page .md (their URLs are public and must keep working)
    // but stay out of llms.txt and llms-full.txt, which follow the navigation.
    const hidden = Boolean(value && typeof value === 'object' && value.display === 'hidden')
    const title = typeof value === 'string' ? value : value?.title || key
    const mdxPath = join(dir, `${key}.mdx`)
    const subDir = join(dir, key)

    if (key === 'index') {
      // Directory root page: url is the directory itself ('' for the site root).
      pages.push({ title, urlPath: urlPrefix, file: mdxPath, section: currentSection, hidden })
    } else if (await exists(mdxPath)) {
      const urlPath = urlPrefix ? `${urlPrefix}/${key}` : key
      pages.push({ title, urlPath, file: mdxPath, section: currentSection, hidden })
    } else if (await exists(join(subDir, '_meta.js'))) {
      // A sub-directory: recurse, and group its pages under its own nav label.
      // A `display: 'children'` folder has no label of its own in the sidebar (its
      // children sit directly under the enclosing separator), so it keeps that
      // section instead of one named after its key.
      const lifted = value && typeof value === 'object' && value.display === 'children'
      await collectPages(
        subDir,
        urlPrefix ? `${urlPrefix}/${key}` : key,
        lifted ? currentSection : title,
        pages
      )
    }
  }
}

// --- mdx -> markdown transform ---------------------------------------------
function stripFrontmatter(src) {
  const m = src.match(/^---\n([\s\S]*?)\n---\n?/)
  if (!m) return { frontmatter: {}, body: src }
  const frontmatter = {}
  for (const line of m[1].split('\n')) {
    const kv = line.match(/^([A-Za-z0-9_-]+):\s*(.*)$/)
    if (kv) frontmatter[kv[1]] = kv[2].replace(/^["']|["']$/g, '').trim()
  }
  return { frontmatter, body: src.slice(m[0].length) }
}

// Split into fenced-code vs prose segments so the prose cleanup never touches
// code. This is essential: code blocks legitimately contain `import openai` /
// `import Anthropic from "@anthropic-ai/sdk"` lines that must survive verbatim.
function splitFences(src) {
  const lines = src.split('\n')
  const segments = []
  let buf = []
  let inFence = false
  const flush = (type) => {
    segments.push({ type, text: buf.join('\n') })
    buf = []
  }
  for (const line of lines) {
    const isFence = /^\s*(```|~~~)/.test(line)
    if (isFence && !inFence) {
      flush('text')
      inFence = true
      buf.push(line)
    } else if (isFence && inFence) {
      buf.push(line)
      flush('code')
      inFence = false
    } else {
      buf.push(line)
    }
  }
  flush(inFence ? 'code' : 'text')
  return segments
}

function parseMdxImports(body, fileDir) {
  const map = {}
  const re = /^import\s+(\w+)\s+from\s+['"](.+?\.mdx)['"]/gm
  let m
  while ((m = re.exec(body)) !== null) map[m[1]] = resolve(fileDir, m[2])
  return map
}

function rewriteLinks(text, pageSet) {
  // Root-relative internal links (`](/errors)`, `](/concepts/verification#x)`)
  // -> the deployed .md URL, so an agent following a link fetches markdown.
  return text.replace(/\]\(\/([^)\s]*)\)/g, (whole, rest) => {
    const [path, hash] = rest.split('#')
    const clean = path.replace(/\/$/, '')
    if (clean && pageSet.has(clean)) return `](${SITE}/${clean}.md${hash ? `#${hash}` : ''})`
    return `](${SITE}/${clean}${hash ? `#${hash}` : ''})`
  })
}

function cleanProse(text, { partials, pageSet }) {
  let out = text
  // MDX comments {/* ... */}
  out = out.replace(/\{\/\*[\s\S]*?\*\/\}/g, '')
  // ESM import/export statements (safe: we are outside code fences here)
  out = out
    .split('\n')
    .filter((l) => !/^\s*(import|export)\b/.test(l))
    .join('\n')
  // Inline imported .mdx partials, e.g. <OpenAiProxyTs /> -> its markdown.
  for (const [name, content] of Object.entries(partials)) {
    out = out.replace(new RegExp(`<${name}\\s*/>`, 'g'), `\n${content}\n`)
  }
  // Videos: the embed and the gallery become markdown (lib/videos.mjs).
  out = out
    .replace(/<Watch\s+id="([^"]+)"\s*\/>/g, (_, id) => watchMarkdown(id, VIDEO_MAP, VIDEO_MANIFEST))
    .replace(/<VideoGallery\s*\/>/g, () => galleryMarkdown(VIDEO_MAP, VIDEO_MANIFEST))
  // Drop remaining JSX component tags (uppercase), keeping their children.
  // `[^>]` matches newlines, so multi-line prop lists collapse too.
  out = out
    .replace(/<[A-Z][A-Za-z0-9.]*(\s[^>]*?)?\/>/g, '') // self-closing
    .replace(/<[A-Z][A-Za-z0-9.]*(\s[^>]*?)?>/g, '') // opening
    .replace(/<\/[A-Z][A-Za-z0-9.]*>/g, '') // closing
  out = rewriteLinks(out, pageSet)
  return out
}

async function transformFile(file, pageSet, seen = new Set()) {
  const abs = resolve(file)
  if (seen.has(abs)) return '' // cycle guard for partials
  seen.add(abs)
  const raw = await readFile(abs, 'utf8')
  const { body } = stripFrontmatter(raw)
  const imports = parseMdxImports(body, dirname(abs))

  // Transform imported partials first so they can be inlined.
  const partials = {}
  for (const [name, ppath] of Object.entries(imports)) {
    if (await exists(ppath)) partials[name] = (await transformFile(ppath, pageSet, seen)).trim()
  }

  const segments = splitFences(body)
  const rendered = segments
    .map((seg) => (seg.type === 'code' ? seg.text : cleanProse(seg.text, { partials, pageSet })))
    .join('\n')

  return `${rendered.replace(/\n{3,}/g, '\n\n').trim()}\n`
}

// The .md twin of the badge page.tsx renders: a status line right under the H1.
function withStatusLine(markdown, status) {
  if (!status.badge) return markdown
  const line = `Status: ${status.label}. ${status.summary}`
  return /^# [^\n]*\n/.test(markdown)
    ? markdown.replace(/^(# [^\n]*\n)/, `$1\n${line}\n`)
    : `${line}\n\n${markdown}`
}

function firstParagraph(markdown) {
  for (const block of markdown.split('\n\n')) {
    const t = block.trim()
    if (!t || t.startsWith('#') || t.startsWith('```')) continue
    return t.replace(/\s+/g, ' ').trim()
  }
  return ''
}

function truncate(s, n) {
  return s.length > n ? `${s.slice(0, n - 1).trimEnd()}…` : s
}

// Delete per-page .md files an earlier run wrote that this run did not, so a
// moved page doesn't leave a stale copy behind. Only files listed in the
// manifest are ever removed, never any other public/ asset; the manifest is
// then rewritten for the next run.
async function removeOrphans(written) {
  let previous
  if (await exists(MANIFEST)) previous = JSON.parse(await readFile(MANIFEST, 'utf8'))
  else {
    // First run (no manifest yet): every .md under public/ was written by this
    // script, so they are all candidates for cleanup.
    const all = await readdir(PUBLIC, { recursive: true })
    previous = all.filter((f) => f.endsWith('.md')).map((f) => f.split(sep).join('/'))
  }
  const keep = new Set(written)
  for (const rel of previous) {
    if (keep.has(rel)) continue
    await rm(join(PUBLIC, rel), { force: true })
    console.log(`Removed orphaned public/${rel}`)
  }
  await writeFile(MANIFEST, `${JSON.stringify([...written].sort(), null, 2)}\n`)
}

async function main() {
  const pages = []
  await collectPages(CONTENT, '', 'Getting started', pages)

  const pageSet = new Set(pages.map((p) => p.urlPath).filter(Boolean))

  // Transform every page and resolve its description.
  for (const page of pages) {
    if (!(await exists(page.file))) {
      throw new Error(`_meta.js references a missing page: ${relative(WEBSITE, page.file)}`)
    }
    const { frontmatter } = stripFrontmatter(await readFile(page.file, 'utf8'))
    page.status = statusOf(frontmatter, relative(WEBSITE, page.file))
    page.markdown = withStatusLine(await transformFile(page.file, pageSet), page.status)
    page.description = frontmatter.description || truncate(firstParagraph(page.markdown), 200)
    page.url = `${SITE}/${page.urlPath || 'index'}`
    page.mdUrl = `${page.url}.md`
  }

  // 1) per-page .md
  const written = []
  for (const page of pages) {
    const rel = `${page.urlPath || 'index'}.md`
    const dest = join(PUBLIC, rel)
    await mkdir(dirname(dest), { recursive: true })
    await writeFile(dest, page.markdown)
    written.push(rel)
  }
  await removeOrphans(written)

  // 2) llms.txt — the llmstxt.org index, grouped by section in nav order.
  const indexLines = [`# ${TITLE}`, '', `> ${TAGLINE}`]
  let section = null
  for (const page of pages) {
    if (page.hidden) continue
    if (page.section !== section) {
      section = page.section
      indexLines.push('', `## ${section}`, '')
    }
    // `statusBadge: false` pages document no SDK surface, so they carry no
    // status here either, as withStatusLine leaves their .md alone.
    const parts = [page.status.badge && `(status: ${page.status.status})`, page.description]
    const text = parts.filter(Boolean).join(' ')
    const desc = text ? `: ${text}` : ''
    indexLines.push(`- [${page.title}](${page.mdUrl})${desc}`)
  }
  indexLines.push('')
  await writeFile(join(PUBLIC, 'llms.txt'), indexLines.join('\n'))

  // 3) llms-full.txt — every page inlined, so an assistant handed this file
  //    alone can emit correct code without following links.
  const fullParts = [
    `# ${TITLE} — full documentation`,
    '',
    `> ${TAGLINE}`,
    '',
    `Source: ${SITE}/  ·  Index: ${SITE}/llms.txt`,
    '',
  ]
  for (const page of pages) {
    if (page.hidden) continue
    fullParts.push('---', '', `Source: ${page.mdUrl}`, '', page.markdown.trim(), '')
  }
  await writeFile(join(PUBLIC, 'llms-full.txt'), `${fullParts.join('\n')}\n`)

  console.log(
    `Generated llms.txt, llms-full.txt, and ${pages.length} per-page .md files under website/public/.`
  )
}

main().catch((err) => {
  console.error(err)
  process.exit(1)
})
