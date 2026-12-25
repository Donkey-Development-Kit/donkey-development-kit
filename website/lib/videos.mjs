// The video map (#2026): one entry per DDK video, keyed by its id. The gallery
// grid, the filters and every <Watch id="…"/> embed are generated from
// data/videos.json, so nothing is copied by hand.
//
// The map holds what editors decide (title, module, tag, page). What publishing
// decides (url, poster, duration) comes from public/videos.json, the manifest
// that the video-making skill's gallery/publish.sh writes (#2027). A map entry
// with no manifest entry is a "coming" video: its card and embed say so, and
// no player is rendered.
//
// validateVideoMap() returns a list of problems; the test in videos.test.mjs
// fails on any of them, and the Watch component throws on an unknown id.

export const TAGS = ['Intro', 'Feature', 'Tutorial']

const FIELDS = ['title', 'module', 'tag', 'page', 'issue']

/**
 * @param {Record<string, any>} map
 * @param {(route: string) => boolean} pageExists  true when a docs route resolves to a content file
 * @returns {string[]}
 */
export function validateVideoMap(map, pageExists) {
  const problems = []
  for (const [id, v] of Object.entries(map)) {
    if (!/^[a-z0-9][a-z0-9-]*$/.test(id)) problems.push(`${id}: id must be kebab-case`)
    for (const f of FIELDS) {
      if (!(f in v)) problems.push(`${id}: missing "${f}"`)
    }
    if ('code' in v && !(Array.isArray(v.code) && v.code.length && v.code.every(g => typeof g === 'string' && g))) {
      problems.push(`${id}: code must be a non-empty list of glob strings`)
    }
    if ('symbols' in v) {
      const sym = v.symbols
      const ok = sym && typeof sym === 'object' && !Array.isArray(sym) && Object.keys(sym).length &&
        Object.values(sym).every(n => Array.isArray(n) && n.length && n.every(x => typeof x === 'string' && x))
      if (!ok) problems.push(`${id}: symbols must map a file to a non-empty list of top-level names`)
    }
    if (typeof v.title !== 'string' || !v.title) problems.push(`${id}: title must be a non-empty string`)
    if (typeof v.module !== 'string' || !v.module) problems.push(`${id}: module must be a non-empty string`)
    if (!TAGS.includes(v.tag)) problems.push(`${id}: tag must be one of ${TAGS.join(', ')}, got ${JSON.stringify(v.tag)}`)
    if (typeof v.page !== 'string' || !v.page.startsWith('/')) problems.push(`${id}: page must be a root-relative route`)
    else if (!pageExists(v.page)) problems.push(`${id}: page ${v.page} does not exist under content/`)
  }
  return problems
}

/** Video ids referenced by <Watch id="…"/> in an MDX source. */
export function watchIds(src) {
  return [...src.matchAll(/<Watch\s+id="([^"]+)"/g)].map(m => m[1])
}

/**
 * Problems in the publish manifest (public/videos.json): every id must be in
 * the map, with an https base URL ending in "/" and a positive duration; an
 * optional `rev` (a hash of the published file) must be a non-empty string.
 * @param {Record<string, any>} manifest the `videos` object of the manifest
 * @param {Record<string, any>} map
 * @returns {string[]}
 */
export function validateManifest(manifest, map) {
  const problems = []
  for (const [id, m] of Object.entries(manifest)) {
    if (!(id in map)) problems.push(`${id}: published, but not in data/videos.json`)
    if (typeof m.base !== 'string' || !/^https:\/\/.+\/$/.test(m.base)) {
      problems.push(`${id}: base must be an https URL ending in "/"`)
    }
    if (!(typeof m.dur === 'number' && m.dur > 0)) problems.push(`${id}: dur must be a positive number of seconds`)
    if ('rev' in m && !(typeof m.rev === 'string' && m.rev)) problems.push(`${id}: rev must be a non-empty string`)
  }
  return problems
}

/**
 * The playable media for a video, or null when it is not published yet.
 * @param {string} id
 * @param {Record<string, any>} manifest the `videos` object of the manifest
 * @returns {{url: string, poster: string, duration: number} | null}
 */
export function mediaOf(id, manifest) {
  const m = manifest[id]
  if (!m) return null
  return { url: `${m.base}${id}.mp4`, poster: `${m.base}${id}.png`, duration: Math.round(m.dur) }
}

/** "m:ss" for a duration in seconds, or "Coming soon" for an unpublished video. */
export function formatDuration(seconds) {
  if (seconds === null) return 'Coming soon'
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}

// The markdown twins of <Watch> and <VideoGallery>, for the llms/.md export
// (scripts/generate-llms.mjs). Links to docs pages stay root-relative; the
// generator rewrites them to the page's .md like any other link.

/** One line naming the video, linked to its mp4 once published. */
export function watchMarkdown(id, map, manifest) {
  const v = map[id]
  if (!v) throw new Error(`<Watch id="${id}"/>: no entry in website/data/videos.json`)
  const media = mediaOf(id, manifest)
  if (!media) return `Video (coming soon): ${v.title}`
  return `Video: [${v.title}](${media.url}) (${formatDuration(media.duration)})`
}

/** The gallery as a list per module: title, tag, duration and related page. */
export function galleryMarkdown(map, manifest) {
  const modules = new Map()
  for (const [id, v] of Object.entries(map)) {
    const media = mediaOf(id, manifest)
    const title = media ? `[${v.title}](${media.url})` : v.title
    const line = `- ${title}: ${v.tag}, ${formatDuration(media ? media.duration : null)}. Related docs: [${v.page}](${v.page})`
    modules.set(v.module, [...(modules.get(v.module) ?? []), line])
  }
  return [...modules].map(([module, lines]) => `## ${module}\n\n${lines.join('\n')}`).join('\n\n')
}
